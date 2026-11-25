"""
Table query engine for aggregate questions over spreadsheets.

RAG hands the LLM a handful of rows, which is useless for "how many people
are in Sales?" or "average salary by department" - the model would have to
guess. Instead we turn the question into a small, declarative QueryPlan,
validate it against the real columns, and execute it with pandas over the
full sheet. The LLM (if used at all) only fills in the plan; it never sees
or produces the number, and no generated code is executed.
"""
from __future__ import annotations

import re
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd
from sqlalchemy.orm import Session

from app.core.logging_config import get_logger
from app.models.document import SPREADSHEET_TYPES, Document, DocumentChunk

logger = get_logger(__name__)

METRICS = ("count", "sum", "avg", "median", "min", "max", "count_distinct")
FILTER_OPS = ("eq", "neq", "contains", "gt", "gte", "lt", "lte", "in")
MAX_GROUPS = 25

_STRONG = re.compile(
    # "number of" only after the/total/what - "phone number of X" is a lookup, not a count
    r"\b(how many|count|(?:^|(?<=\bthe )|(?<=\btotal )|(?<=\bwhat )|(?<=\bwhats ))number of|total|sum|average|avg|"
    r"mean|median|maximum|minimum|max|min|highest|lowest|"
    r"largest|smallest|biggest|distinct|unique|breakdown|combined)\b",
    re.IGNORECASE,
)


_WHICH_MOST = re.compile(r"\b(which|what)\s+[\w\s]+?\s+(has|have|had)\s+the\s+(most|fewest|least)\b", re.IGNORECASE)


def is_analytic_question(question: str) -> bool:
    return bool(_STRONG.search(question) or _WHICH_MOST.search(question))


# ---------------------------------------------------------------- tables


@dataclass
class Table:
    key: str
    document_id: uuid.UUID
    filename: str
    sheet: str
    columns: list[str]
    df: pd.DataFrame

    def schema(self, samples: int = 4) -> dict:
        cols = []
        for c in self.columns:
            series = self.df[c].dropna()
            numeric = to_number(series).notna().mean() > 0.8 if len(series) else False
            cols.append(
                {
                    "name": c,
                    "type": "number" if numeric else "text",
                    "examples": [str(v) for v in series.drop_duplicates().head(samples)],
                }
            )
        return {"table": self.key, "file": self.filename, "sheet": self.sheet, "rows": len(self.df), "columns": cols}


_cache: OrderedDict[tuple, list[Table]] = OrderedDict()
_cache_lock = threading.Lock()
_CACHE_SIZE = 32


def load_tables(db: Session, document_ids: list[uuid.UUID]) -> list[Table]:
    docs = (
        db.query(Document)
        .filter(Document.id.in_(document_ids), Document.file_type.in_(SPREADSHEET_TYPES))
        .all()
    )
    tables: list[Table] = []
    for doc in docs:
        cache_key = (doc.id, doc.updated_at, doc.chunk_count)
        with _cache_lock:
            cached = _cache.get(cache_key)
            if cached is not None:
                _cache.move_to_end(cache_key)
        if cached is None:
            cached = _build_tables(db, doc)
            with _cache_lock:
                _cache[cache_key] = cached
                while len(_cache) > _CACHE_SIZE:
                    _cache.popitem(last=False)
        tables.extend(cached)
    return tables


def _build_tables(db: Session, doc: Document) -> list[Table]:
    rows = (
        db.query(DocumentChunk.sheet_name, DocumentChunk.row_data)
        .filter(DocumentChunk.document_id == doc.id)
        .order_by(DocumentChunk.chunk_index)
        .all()
    )
    by_sheet: dict[str, list[dict]] = {}
    for sheet, data in rows:
        by_sheet.setdefault(sheet or "Sheet1", []).append(data or {})

    sheets_meta = (doc.doc_metadata or {}).get("sheets", {})
    out = []
    for sheet, records in by_sheet.items():
        columns = sheets_meta.get(sheet, {}).get("columns") or list(dict.fromkeys(k for r in records for k in r))
        df = pd.DataFrame.from_records(records, columns=columns)
        out.append(Table(key=f"{doc.id}:{sheet}", document_id=doc.id, filename=doc.filename, sheet=sheet, columns=columns, df=df))
    return out


# ---------------------------------------------------------------- plan


@dataclass
class Filter:
    column: str
    op: str
    value: object


@dataclass
class QueryPlan:
    table: str
    metric: str
    column: str | None = None
    filters: list[Filter] = field(default_factory=list)
    group_by: str | None = None
    order: str = "desc"
    limit: int = 10

    def describe(self) -> str:
        what = "rows" if self.metric == "count" else f"{self.metric} of {self.column}"
        if self.metric == "count_distinct":
            what = f"distinct values of {self.column}"
        parts = [what]
        if self.filters:
            parts.append("where " + " and ".join(_describe_filter(f) for f in self.filters))
        if self.group_by:
            parts.append(f"grouped by {self.group_by}")
        return ", ".join(parts)


def _describe_filter(f: Filter) -> str:
    sym = {"eq": "=", "neq": "≠", "gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "contains": "contains", "in": "in"}[f.op]
    val = ", ".join(map(str, f.value)) if isinstance(f.value, list) else f.value
    return f"{f.column} {sym} {val}"


class PlanError(ValueError):
    pass


def _match_column(name: str | None, columns: list[str]) -> str | None:
    if name is None:
        return None
    norm = _norm(name)
    for c in columns:
        if _norm(c) == norm:
            return c
    return None


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def validate_plan(raw: dict, tables: list[Table]) -> tuple[QueryPlan, Table]:
    """Check an untrusted plan (e.g. from the LLM) against real tables/columns."""
    if not isinstance(raw, dict):
        raise PlanError("plan must be an object")
    table = next((t for t in tables if t.key == raw.get("table")), None)
    if table is None:
        raise PlanError(f"unknown table {raw.get('table')!r}")

    metric = str(raw.get("metric", "")).lower()
    if metric not in METRICS:
        raise PlanError(f"unsupported metric {metric!r}")

    column = _match_column(raw.get("column"), table.columns)
    if metric != "count" and column is None:
        raise PlanError(f"metric {metric} needs a valid column")

    filters = []
    for f in raw.get("filters") or []:
        col = _match_column(f.get("column"), table.columns)
        op = str(f.get("op", "")).lower()
        if col is None or op not in FILTER_OPS:
            raise PlanError(f"bad filter {f!r}")
        value = f.get("value")
        if op == "in" and not isinstance(value, list):
            value = [value]
        filters.append(Filter(col, op, value))

    group_by = _match_column(raw.get("group_by"), table.columns) if raw.get("group_by") else None
    if raw.get("group_by") and group_by is None:
        raise PlanError(f"unknown group_by column {raw.get('group_by')!r}")

    order = "asc" if str(raw.get("order", "desc")).lower() == "asc" else "desc"
    try:
        limit = max(1, min(int(raw.get("limit") or 10), MAX_GROUPS))
    except (TypeError, ValueError):
        limit = 10

    return QueryPlan(table.key, metric, column, filters, group_by, order, limit), table


# ---------------------------------------------------------------- execution

_NUM_JUNK = re.compile(r"[,\s$€£₹%]")


def to_number(series: pd.Series) -> pd.Series:
    s = series.astype(str).str.strip()
    negative = s.str.match(r"^\(.*\)$")
    s = s.str.replace(r"^\((.*)\)$", r"\1", regex=True).str.replace(_NUM_JUNK, "", regex=True)
    nums = pd.to_numeric(s, errors="coerce")
    return nums.where(~negative, -nums)


def _to_date(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", dayfirst=False, format="mixed")


def _apply_filter(df: pd.DataFrame, f: Filter) -> pd.Series:
    col = df[f.column]
    if f.op in ("gt", "gte", "lt", "lte"):
        nums = to_number(col)
        target = pd.to_numeric(_NUM_JUNK.sub("", str(f.value)), errors="coerce")
        lhs, rhs = nums, target
        if pd.isna(target) or nums.notna().mean() < 0.5:
            lhs, rhs = _to_date(col), pd.to_datetime(str(f.value), errors="coerce")
            if pd.isna(rhs):
                raise PlanError(f"can't compare {f.column} with {f.value!r}")
        return {"gt": lhs > rhs, "gte": lhs >= rhs, "lt": lhs < rhs, "lte": lhs <= rhs}[f.op].fillna(False)

    text = col.astype(str).str.strip().str.lower()
    if f.op == "contains":
        return text.str.contains(str(f.value).strip().lower(), regex=False, na=False)
    if f.op == "in":
        values = {str(v).strip().lower() for v in f.value}
        return text.isin(values)
    mask = text == str(f.value).strip().lower()
    return ~mask if f.op == "neq" else mask


@dataclass
class TableAnswer:
    plan: QueryPlan
    table: Table
    rows_scanned: int
    rows_matched: int
    value: float | int | None = None
    groups: list[tuple[str, float]] = field(default_factory=list)
    example_rows: list[dict] = field(default_factory=list)

    def markdown(self) -> str:
        p, t = self.plan, self.table
        where = (" where " + " and ".join(_describe_filter(f) for f in p.filters)) if p.filters else ""
        scope = f"{self.rows_matched:,} of {self.rows_scanned:,} rows in {t.filename}" + (
            f" ({t.sheet})" if t.filename.lower().endswith(("xlsx", "xls")) else ""
        )
        if p.group_by:
            label = "Rows" if p.metric == "count" else f"{_METRIC_NAME[p.metric].title()} {p.column}"
            if p.metric == "count_distinct":
                label = f"Distinct {p.column}"
            lines = [f"{label} by **{p.group_by}**{where} [1]:", "", f"| {p.group_by} | {label} |", "|---|---:|"]
            lines += [f"| {g} | {_fmt(v)} |" for g, v in self.groups]
            lines += ["", f"_Computed over {scope}._"]
            return "\n".join(lines)

        if p.metric == "count":
            head = f"**{_fmt(self.value)}** rows match{where} [1]."
        elif p.metric == "count_distinct":
            head = f"There are **{_fmt(self.value)}** distinct values of {p.column}{where} [1]."
        else:
            head = f"The {_METRIC_NAME[p.metric]} {p.column}{where} is **{_fmt(self.value)}** [1]."
        lines = [head]
        if p.metric in ("min", "max") and self.example_rows:
            lines.append("")
            lines.append("Matching record" + ("s" if len(self.example_rows) > 1 else "") + ":")
            for r in self.example_rows:
                lines.append("- " + " · ".join(f"{k}: {v}" for k, v in list(r.items())[:6]))
        lines += ["", f"_Computed over {scope}._"]
        return "\n".join(lines)


_METRIC_NAME = {"avg": "average", "sum": "total", "min": "minimum", "max": "maximum", "median": "median"}


def _fmt(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "n/a"
    if isinstance(v, float):
        return f"{v:,.0f}" if v.is_integer() else f"{v:,.2f}"
    if isinstance(v, int):
        return f"{v:,}"
    return str(v)


def execute_plan(plan: QueryPlan, table: Table) -> TableAnswer:
    df = table.df
    mask = pd.Series(True, index=df.index)
    for f in plan.filters:
        mask &= _apply_filter(df, f)
    sub = df[mask]
    ans = TableAnswer(plan=plan, table=table, rows_scanned=len(df), rows_matched=int(len(sub)))

    def agg(frame: pd.DataFrame):
        if plan.metric == "count":
            return int(len(frame))
        if plan.metric == "count_distinct":
            return int(frame[plan.column].dropna().astype(str).str.strip().str.lower().nunique())
        nums = to_number(frame[plan.column]).dropna()
        if nums.empty:
            return None
        fn = {"sum": nums.sum, "avg": nums.mean, "median": nums.median, "min": nums.min, "max": nums.max}[plan.metric]
        return float(fn())

    if plan.metric not in ("count", "count_distinct") and to_number(df[plan.column]).notna().mean() < 0.5:
        raise PlanError(f"column {plan.column} isn't numeric")

    if plan.group_by:
        groups = []
        for key, frame in sub.groupby(sub[plan.group_by].fillna("(blank)").astype(str).str.strip(), sort=False):
            groups.append((key, agg(frame)))
        groups = [g for g in groups if g[1] is not None]
        groups.sort(key=lambda g: g[1], reverse=plan.order == "desc")
        ans.groups = groups[: plan.limit]
        return ans

    ans.value = agg(sub)
    if plan.metric in ("min", "max") and ans.value is not None:
        nums = to_number(sub[plan.column])
        ans.example_rows = [
            {k: v for k, v in r.items() if pd.notna(v)} for r in sub[nums == ans.value].head(3).to_dict("records")
        ]
    return ans


# ---------------------------------------------------------------- heuristic planner

_METRIC_WORDS = [
    ("count_distinct", r"\b(distinct|unique|different)\b"),
    ("avg", r"\b(average|avg|mean)\b"),
    ("median", r"\bmedian\b"),
    ("sum", r"\b(total|sum|combined|overall)\b"),
    ("max", r"\b(highest|maximum|max|largest|biggest|most|top)\b"),
    ("min", r"\b(lowest|minimum|min|smallest|least|fewest|bottom)\b"),
    ("count", r"\b(how many|count|(?:^|(?<=\bthe )|(?<=\btotal )|(?<=\bwhat )|(?<=\bwhats )|(?<=\bwhat\'s ))number of)\b"),
]
_COMPARE = [
    ("gte", r"(?:at least|no less than|>=)"),
    ("lte", r"(?:at most|no more than|<=)"),
    ("gt", r"(?:over|above|greater than|more than|higher than|after|>)"),
    ("lt", r"(?:under|below|less than|lower than|before|<)"),
]


def _mentions(question: str, phrase: str) -> bool:
    words = [w for w in re.split(r"[\s_\-/]+", phrase.lower()) if w]
    if not words:
        return False
    *head, last = words
    # plural of the last word: city -> cities, branch -> branches, salary -> salaries
    if last.endswith("y") and len(last) > 2:
        last_re = re.escape(last[:-1]) + r"(?:y|ies)"
    else:
        last_re = re.escape(last) + r"(?:s|es)?"
    pattern = r"\b" + r"[\s_\-/]*".join([*(re.escape(w) for w in head), last_re]) + r"\b"
    return re.search(pattern, question.lower()) is not None


# numeric-looking columns that are labels, not quantities
_IDENTIFIER_COLUMN = re.compile(r"\b(id|phone|mobile|contact|zip|pin|postal|code|no|number|year|date)\b", re.IGNORECASE)
# words people use for a column they don't name ("who earns the most")
_MEASURE_SYNONYMS = {
    r"\b(earn|earns|earning|paid|pay|income|ctc|compensation|wage|wages)\b": ("salary", "pay", "income", "ctc", "wage", "compensation"),
    r"\b(cost|costs|spent|spend|price|priced)\b": ("cost", "price", "amount", "spend"),
    r"\b(sold|sales|revenue)\b": ("revenue", "sales", "amount"),
}


def _numeric_columns(table: Table) -> list[str]:
    out = []
    for c in table.columns:
        values = table.df[c].dropna()
        if len(values) and to_number(values).notna().mean() > 0.8 and not _IDENTIFIER_COLUMN.search(c.replace("_", " ")):
            out.append(c)
    return out


# nouns that mean "rows of this sheet" when counted
_ROW_NOUNS = {
    "row", "record", "entry", "entries", "line", "item", "people", "person", "persons", "employee", "staff",
    "member", "user", "customer", "client", "student", "order", "product", "transaction", "account", "case",
    "ticket", "invoice", "vendor", "supplier", "deal", "lead", "contact", "candidate", "patient", "team",
}


def _counts_rows_of(q: str, table: Table) -> bool:
    """For "how many <noun> ...", is <noun> something this table has rows of?
    "how many days of leave" is not about the employee sheet; "how many staff" is."""
    m = re.search(r"\bhow many ([a-z][a-z\-]*)", q)
    if not m:
        return True
    noun = m.group(1)
    singular = re.sub(r"(ies)$", "y", noun)
    singular = re.sub(r"(?<!s)s$", "", singular)
    if noun in _ROW_NOUNS or singular in _ROW_NOUNS:
        return True
    stem = re.sub(r"\.[a-z]+$", "", table.filename.lower())
    if any(singular and w.startswith(singular[:5]) for w in re.split(r"[\s_\-]+", stem) if len(w) > 3):
        return True
    if any(_mentions(noun, c) for c in table.columns):
        return True
    return _value_hits(noun, table) > 0


def _implied_measure(q: str, numeric: list[str]) -> str | None:
    for pattern, hints in _MEASURE_SYNONYMS.items():
        if re.search(pattern, q):
            for c in numeric:
                if any(h in c.lower() for h in hints):
                    return c
    return None


def heuristic_plan(question: str, tables: list[Table]) -> tuple[QueryPlan, Table] | None:
    q = question.lower()

    metric = None
    # "at least 5" / "more than 10" are filters, not the metric
    q_metric = re.sub(r"\b(at least|at most|no less than|no more than|more than|less than|fewer than)\b", " ", q)
    for name, pattern in _METRIC_WORDS:
        if re.search(pattern, q_metric):
            metric = name
            break
    if metric is None and not _WHICH_MOST.search(q):
        return None
    # "how many ... total" is still a count
    if metric in ("sum",) and re.search(r"\b(how many|the number of)\b", q):
        metric = "count"

    best: tuple[float, Table] | None = None
    for t in tables:
        score = sum(2 for c in t.columns if _mentions(q, c))
        stem = re.sub(r"\.[a-z]+$", "", t.filename.lower())
        if any(w in q for w in re.split(r"[\s_\-]+", stem) if len(w) > 3):
            score += 3
        score += _value_hits(q, t) * 1.5
        if _implied_measure(q, _numeric_columns(t)):
            score += 2
        if best is None or score > best[0]:
            best = (score, t)
    # the question has to mention something about the table (a column, a value,
    # or the file name), otherwise "how many days of leave do I get" would be
    # answered with a row count of whatever sheet happens to be uploaded
    if best is None or best[0] == 0:
        return None
    table = best[1]
    numeric = _numeric_columns(table)
    if metric == "count" and not _counts_rows_of(q, table):
        return None

    # "which department has the most employees" -> count grouped by department, top 1
    m = re.search(r"\b(?:which|what)\s+([a-z0-9 _\-]+?)\s+(?:has|have|had)\s+the\s+(most|fewest|least)\b", q)
    if m and not any(_mentions(q[m.end():], c) for c in numeric):
        col = next((c for c in table.columns if _mentions(m.group(1), c)), None)
        if col:
            order = "desc" if m.group(2) == "most" else "asc"
            filters = _value_filters(q, table, exclude={col})
            return QueryPlan(table.key, "count", None, filters, col, order, 1), table

    group_by = None
    m = re.search(r"\b(?:by|per|for each|each|across|grouped by|broken down by)\s+([a-z0-9 _\-]+)", q)
    if m:
        tail = m.group(1)
        candidates = [c for c in table.columns if _mentions(tail[: len(c) + 12], c)]
        if candidates:
            group_by = max(candidates, key=len)

    column = None
    if metric in ("sum", "avg", "median", "min", "max"):
        mentioned = [c for c in numeric if _mentions(q, c) and c != group_by]
        if mentioned:
            column = max(mentioned, key=len)
        elif _implied_measure(q, numeric):
            column = _implied_measure(q, numeric)
        elif len(numeric) == 1:
            column = numeric[0]
        else:
            return None
    elif metric == "count_distinct":
        mentioned = [c for c in table.columns if _mentions(q, c) and c != group_by]
        if not mentioned:
            return None
        column = max(mentioned, key=len)

    filters = _value_filters(q, table, exclude={group_by, column})
    filters += _comparison_filters(q, table, numeric, metric_column=column)

    return QueryPlan(table.key, metric, column, filters, group_by, "desc", 10), table


def _categorical_columns(table: Table) -> list[str]:
    n = max(len(table.df), 1)
    out = []
    for c in table.columns:
        s = table.df[c].dropna()
        if s.empty:
            continue
        uniq = s.astype(str).str.strip().str.lower().nunique()
        if uniq <= max(60, n * 0.2):
            out.append(c)
    return out


def _value_hits(q: str, t: Table) -> int:
    hits = 0
    for c in _categorical_columns(t):
        for v in t.df[c].dropna().astype(str).str.strip().unique()[:200]:
            if len(v) >= 3 and not v.replace(".", "").isdigit() and re.search(rf"\b{re.escape(v.lower())}\b", q):
                hits += 1
    return hits


def _value_filters(q: str, table: Table, exclude: set) -> list[Filter]:
    filters = []
    for c in _categorical_columns(table):
        if c in exclude:
            continue
        values = []
        for v in table.df[c].dropna().astype(str).str.strip().unique()[:500]:
            if len(v) < 2 or v.replace(".", "").isdigit():
                continue
            if _mentions(q, c) and v.lower() == c.lower():
                continue
            if re.search(rf"\b{re.escape(v.lower())}\b", q):
                values.append(v)
        # drop values that are substrings of longer matched values ("Sales" vs "Sales Ops")
        values = [v for v in values if not any(v != o and v.lower() in o.lower() for o in values)]
        if len(values) == 1:
            filters.append(Filter(c, "eq", values[0]))
        elif len(values) > 1:
            filters.append(Filter(c, "in", values))
    return filters


def _comparison_filters(q: str, table: Table, numeric: list[str], metric_column: str | None) -> list[Filter]:
    filters = []
    for op, words in _COMPARE:
        for m in re.finditer(rf"{words}\s+\$?([\d][\d,]*(?:\.\d+)?|\d{{4}}-\d{{2}}-\d{{2}})", q):
            before = q[: m.start()]
            col = None
            # nearest column mentioned before the comparison
            positions = []
            for c in table.columns:
                for cm in re.finditer(r"\b" + re.escape(c.lower()) + r"s?\b", before):
                    positions.append((cm.end(), c))
            if positions:
                col = max(positions)[1]
            elif metric_column:
                col = metric_column
            elif _implied_measure(q, numeric):
                col = _implied_measure(q, numeric)
            elif len(numeric) == 1:
                col = numeric[0]
            if col:
                filters.append(Filter(col, op, m.group(1).replace(",", "")))
        q = re.sub(rf"{words}\s+\$?[\d][\d,.-]*", " ", q)  # don't let "at least" also match "less than"
    return filters


# ---------------------------------------------------------------- entry point


def answer_table_question(
    db: Session, question: str, document_ids: list[uuid.UUID], llm_planner=None
) -> TableAnswer | None:
    """Try to answer an aggregate question from spreadsheets. None = not applicable."""
    if not document_ids or not is_analytic_question(question):
        return None
    tables = [t for t in load_tables(db, document_ids) if len(t.df)]
    if not tables:
        return None

    candidates = []
    if llm_planner is not None:
        try:
            raw = llm_planner(question, [t.schema() for t in tables])
            if raw and raw.get("table"):
                candidates.append(validate_plan(raw, tables))
        except PlanError as exc:
            logger.info("LLM plan rejected: %s", exc)
        except Exception:  # noqa: BLE001
            logger.exception("LLM planner failed")
    if not candidates:
        planned = heuristic_plan(question, tables)
        if planned:
            candidates.append(planned)

    for plan, table in candidates:
        try:
            started = datetime.now()
            answer = execute_plan(plan, table)
            logger.info("table query %s on %s in %.1fms", plan.describe(), table.key, (datetime.now() - started).total_seconds() * 1000)
            return answer
        except PlanError as exc:
            logger.info("table plan failed: %s", exc)
    return None
