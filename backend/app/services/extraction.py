"""
Turns an uploaded file into a list of ExtractedUnits (future DocumentChunks).

Spreadsheets: one unit per data row, with the row kept as a column->value
dict so exact lookups and the table query engine don't depend on embeddings.
PDFs: paragraphs are packed into passages of roughly PDF_TARGET_CHARS, never
crossing a page boundary, so every citation points at a single page.
"""
import re
from dataclasses import dataclass, field

import fitz  # PyMuPDF
import pandas as pd

from app.core.logging_config import get_logger

logger = get_logger(__name__)

PDF_TARGET_CHARS = 900
PDF_MIN_CHARS = 200
_CSV_ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass
class ExtractedUnit:
    content: str
    row_data: dict = field(default_factory=dict)
    source_location: str = ""
    sheet_name: str | None = None


@dataclass
class ExtractionResult:
    units: list[ExtractedUnit]
    metadata: dict


class ExtractionError(Exception):
    pass


def _clean_cell(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    text = str(value).strip()
    # Excel hands back whole numbers as "42.0" when the column has blanks
    if re.fullmatch(r"-?\d+\.0", text):
        text = text[:-2]
    return text or None


def _row_to_text(row: dict) -> str:
    return "\n".join(f"{k}: {v}" for k, v in row.items())


def _read_csv(path: str) -> pd.DataFrame:
    last_error: Exception | None = None
    for enc in _CSV_ENCODINGS:
        try:
            return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding=enc, sep=None, engine="python")
        except UnicodeDecodeError as exc:
            last_error = exc
    raise ExtractionError(f"Could not decode CSV file: {last_error}")


def _dedupe_columns(columns) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for i, col in enumerate(columns):
        name = str(col).strip()
        if not name or name.lower().startswith("unnamed:"):
            name = f"Column {i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        out.append(name)
    return out


def extract_spreadsheet(path: str, file_type: str) -> ExtractionResult:
    try:
        if file_type == "csv":
            sheets = {"Sheet1": _read_csv(path)}
        else:
            sheets = pd.read_excel(path, sheet_name=None, dtype=str, keep_default_na=False, na_values=[""])
    except ExtractionError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError(f"Failed to parse spreadsheet: {exc}") from exc

    units: list[ExtractedUnit] = []
    sheet_meta: dict = {}

    for sheet_name, df in sheets.items():
        df = df.dropna(axis=0, how="all").dropna(axis=1, how="all")
        df.columns = _dedupe_columns(df.columns)
        sheet_meta[sheet_name] = {"rows": int(len(df)), "columns": list(df.columns)}

        for row_idx, row in df.iterrows():
            row_dict = {}
            for col, val in row.items():
                cleaned = _clean_cell(val)
                if cleaned is not None:
                    row_dict[col] = cleaned
            if not row_dict:
                continue
            # +2: pandas is 0-indexed and row 1 is the header
            loc = f"row {row_idx + 2}" if file_type == "csv" else f"{sheet_name}, row {row_idx + 2}"
            units.append(
                ExtractedUnit(content=_row_to_text(row_dict), row_data=row_dict, source_location=loc, sheet_name=str(sheet_name))
            )

    return ExtractionResult(
        units=units,
        metadata={"sheets": sheet_meta, "total_rows": sum(s["rows"] for s in sheet_meta.values())},
    )


def _split_long(text: str, limit: int) -> list[str]:
    """Split an oversized paragraph on sentence boundaries."""
    if len(text) <= limit:
        return [text]
    parts, buf = [], ""
    for sentence in _SENTENCE_SPLIT.split(text):
        if buf and len(buf) + len(sentence) + 1 > limit:
            parts.append(buf)
            buf = sentence
        else:
            buf = f"{buf} {sentence}".strip()
    if buf:
        parts.append(buf)
    # a single sentence longer than the limit: hard wrap
    out = []
    for p in parts:
        if len(p) > limit * 1.5:
            out.extend(p[i : i + limit] for i in range(0, len(p), limit))
        else:
            out.append(p)
    return out


def pack_paragraphs(text: str, target: int = PDF_TARGET_CHARS, minimum: int = PDF_MIN_CHARS) -> list[str]:
    paragraphs = [re.sub(r"[ \t]*\n[ \t]*", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    pieces: list[str] = []
    for p in paragraphs:
        if p:
            pieces.extend(_split_long(p, target))

    passages: list[str] = []
    buf = ""
    for piece in pieces:
        if buf and len(buf) + len(piece) + 2 > target and len(buf) >= minimum:
            passages.append(buf)
            buf = piece
        else:
            buf = f"{buf}\n\n{piece}" if buf else piece
    if buf:
        if passages and len(buf) < minimum // 2:
            passages[-1] = f"{passages[-1]}\n\n{buf}"
        else:
            passages.append(buf)
    return passages


def extract_pdf(path: str) -> ExtractionResult:
    units: list[ExtractedUnit] = []
    try:
        with fitz.open(path) as doc:
            if doc.needs_pass:
                raise ExtractionError("This PDF is password protected.")
            page_count = doc.page_count
            empty_pages = 0
            for page_index in range(page_count):
                text = (doc.load_page(page_index).get_text("text") or "").strip()
                if not text:
                    empty_pages += 1
                    continue
                for passage in pack_paragraphs(text):
                    units.append(ExtractedUnit(content=passage, source_location=f"Page {page_index + 1}"))
    except ExtractionError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError(f"Failed to parse PDF: {exc}") from exc

    if not units and page_count:
        raise ExtractionError("No selectable text found - this looks like a scanned PDF (OCR isn't supported yet).")

    return ExtractionResult(
        units=units,
        metadata={"page_count": page_count, "empty_pages": empty_pages, "total_chunks": len(units)},
    )


def extract_document(path: str, file_type: str) -> ExtractionResult:
    file_type = file_type.lower()
    if file_type in ("xlsx", "xls", "csv"):
        return extract_spreadsheet(path, file_type)
    if file_type == "pdf":
        return extract_pdf(path)
    raise ExtractionError(f"Unsupported file type: {file_type}")
