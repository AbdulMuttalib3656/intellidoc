"""
Retrieval + table-engine benchmark.

    # needs an EMPTY Postgres database; it will be migrated and filled
    DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/intellidoc_eval \
        python -m eval.benchmark

Compares three retrieval strategies on the same labelled questions:
  v1_original  - the algorithm this project started with
                 (ILIKE on the whole question + unfiltered top-8 vectors)
  vector_only  - Chroma similarity, top-8
  hybrid       - current retrieval (exact + full-text + vectors, RRF, relevance gate)

Writes eval/results.json + eval/RESULTS.md (or *_holdout with --holdout).
"""
import json
import os
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_tmp = os.environ.get("EVAL_WORK_DIR") or tempfile.mkdtemp(prefix="intellidoc-eval-")
REUSE = "--reuse" in sys.argv  # re-score against an already-built workspace
HOLDOUT = "--holdout" in sys.argv  # questions never used while tuning
os.environ.setdefault("EMBEDDING_PROVIDER", "local")
os.environ["CHROMA_PERSIST_DIR"] = f"{_tmp}/chroma"
os.environ["UPLOAD_DIR"] = f"{_tmp}/uploads"
os.environ["GEMINI_API_KEY"] = os.environ.get("EVAL_GEMINI_API_KEY", "")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", "eval-only-secret-key-not-used-for-anything-real")

from sqlalchemy import String, func  # noqa: E402

import app.models  # noqa: E402,F401
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.document import Document, DocumentChunk  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import tabular  # noqa: E402
from app.services.embeddings import get_embedder  # noqa: E402
from app.services.ingestion import process_document  # noqa: E402
from app.services.retrieval import retrieve  # noqa: E402
from app.services.vector_store import query_similar  # noqa: E402
from eval.dataset import make_aggregate_questions, make_employees, make_handbook_pdf, make_queries  # noqa: E402

TOP_K = 8


# ------------------------------------------------------------------ systems


def v1_original(db, query: str) -> list:
    """Faithful copy of the starting implementation's ranking."""
    like = f"%{query.strip()}%"
    structured = (
        db.query(DocumentChunk.id)
        .filter((DocumentChunk.content.ilike(like)) | (DocumentChunk.row_data.cast(String).ilike(like)))
        .limit(TOP_K)
        .all()
    )
    scores = {r[0]: 1.0 for r in structured}
    for h in query_similar(query, top_k=TOP_K):
        import uuid

        cid = uuid.UUID(h["metadata"]["chunk_id"])
        s = 1.0 - (1.0 - h["similarity"]) / 2.0  # old code: 1 - distance/2
        if s > scores.get(cid, -1):
            scores[cid] = s
    return [c for c, _ in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)][:TOP_K]


def vector_only(db, query: str) -> list:
    import uuid

    return [uuid.UUID(h["metadata"]["chunk_id"]) for h in query_similar(query, top_k=TOP_K)]


def vector_only_ranked(query: str, k: int) -> list[tuple]:
    import uuid

    return [(uuid.UUID(h["metadata"]["chunk_id"]), round(h["similarity"], 3)) for h in query_similar(query, top_k=k)]


def hybrid(db, query: str, user) -> list:
    return [c.chunk_id for c in retrieve(db, query, user, limit=TOP_K)]


# ------------------------------------------------------------------ helpers


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def setup_workspace():
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(cfg, "head")

    db = SessionLocal()
    if REUSE:
        user = db.query(User).filter(User.email == "eval@example.com").one()
        get_embedder().embed(["warm up"])
        prev = json.loads((Path(__file__).parent / "results.json").read_text(encoding="utf-8"))
        return db, user, make_employees(), prev["ingestion"]
    if db.query(User).count():
        raise SystemExit("Refusing to run: the target database isn't empty.")
    user = User(email="eval@example.com", full_name="Eval", hashed_password=hash_password("evalpass1"), role="admin")
    db.add(user)
    db.commit()

    os.makedirs(os.environ["UPLOAD_DIR"], exist_ok=True)
    df = make_employees()
    csv_path = os.path.join(os.environ["UPLOAD_DIR"], "employees.csv")
    df.to_csv(csv_path, index=False)
    pdf_path = os.path.join(os.environ["UPLOAD_DIR"], "handbook.pdf")
    make_handbook_pdf(pdf_path)

    get_embedder().embed(["warm up"])  # load the model before timing anything

    ingest = {}
    for name, path, ftype in [("employees.csv", csv_path, "csv"), ("handbook.pdf", pdf_path, "pdf")]:
        doc = Document(
            filename=name, stored_filename=os.path.basename(path), file_type=ftype,
            file_size_bytes=os.path.getsize(path), storage_path=path, uploaded_by=user.id, doc_metadata={},
        )
        db.add(doc)
        db.commit()
        t0 = time.perf_counter()
        process_document(doc.id)
        elapsed = time.perf_counter() - t0
        db.refresh(doc)
        assert doc.status == "completed", doc.error_message
        ingest[name] = {"chunks": doc.chunk_count, "seconds": round(elapsed, 2),
                        "chunks_per_sec": round(doc.chunk_count / elapsed, 1)}
    return db, user, df, ingest


def target_matcher(db):
    rows = db.query(DocumentChunk.id, DocumentChunk.row_data, DocumentChunk.source_location).all()
    by_target = defaultdict(set)
    for cid, data, loc in rows:
        if data and data.get("Employee ID"):
            by_target[("row", data["Employee ID"])].add(cid)
        elif loc.startswith("Page "):
            by_target[("page", int(loc.split()[1]))].add(cid)
    return by_target


# ------------------------------------------------------------------ main


def main():
    db, user, df, ingest = setup_workspace()
    queries = make_queries(df, holdout=HOLDOUT)
    targets = target_matcher(db)
    systems = {
        "v1_original": lambda q: v1_original(db, q),
        "vector_only": lambda q: vector_only(db, q),
        "hybrid": lambda q: hybrid(db, q, user),
    }

    # warm-up so first-query overhead doesn't skew latency
    for fn in systems.values():
        fn("warm up query")

    per = {s: defaultdict(lambda: {"n": 0, "r1": 0, "r5": 0, "rr": 0.0, "empty": 0}) for s in systems}
    latency = {s: [] for s in systems}
    misses: list[dict] = []

    for q in queries:
        for name, fn in systems.items():
            t0 = time.perf_counter()
            ranked = fn(q.text)
            latency[name].append((time.perf_counter() - t0) * 1000)
            bucket = per[name][q.category]
            bucket["n"] += 1
            if not ranked:
                bucket["empty"] += 1
            if q.target is None:
                continue
            gold = targets[q.target]
            rank = next((i for i, cid in enumerate(ranked, start=1) if cid in gold), None)
            if rank == 1:
                bucket["r1"] += 1
            if rank and rank <= 5:
                bucket["r5"] += 1
            if rank:
                bucket["rr"] += 1.0 / rank
            if name == "hybrid" and rank != 1:
                sem = vector_only_ranked(q.text, 24)
                gold_sem = next(((i, s) for i, (c, s) in enumerate(sem, 1) if c in gold), (None, None))
                misses.append({"category": q.category, "q": q.text, "hybrid_rank": rank,
                               "gold_semantic_rank": gold_sem[0], "gold_similarity": gold_sem[1],
                               "top_semantic_similarity": round(sem[0][1], 3) if sem else None})

    report = {"ingestion": ingest, "holdout": HOLDOUT,
              "dataset": {"rows": len(df), "policy_pages": 12, "queries": len(queries)}, "systems": {}}
    for name in systems:
        cats = {}
        ans_n = ans_r1 = ans_r5 = ans_rr = ans_empty = 0
        for cat, b in per[name].items():
            if cat == "unanswerable":
                cats[cat] = {"n": b["n"], "correctly_rejected": round(b["empty"] / b["n"], 4)}
                continue
            cats[cat] = {"n": b["n"], "recall@1": round(b["r1"] / b["n"], 4), "recall@5": round(b["r5"] / b["n"], 4),
                         "mrr": round(b["rr"] / b["n"], 4), "wrongly_rejected": round(b["empty"] / b["n"], 4)}
            ans_n += b["n"]
            ans_r1 += b["r1"]
            ans_r5 += b["r5"]
            ans_rr += b["rr"]
            ans_empty += b["empty"]
        lat = latency[name]
        report["systems"][name] = {
            "overall": {"n": ans_n, "recall@1": round(ans_r1 / ans_n, 4), "recall@5": round(ans_r5 / ans_n, 4),
                        "mrr": round(ans_rr / ans_n, 4), "wrongly_rejected": round(ans_empty / ans_n, 4)},
            "by_category": cats,
            "latency_ms": {"p50": round(pct(lat, 0.5), 1), "p95": round(pct(lat, 0.95), 1),
                           "mean": round(statistics.mean(lat), 1)},
        }

    # ---- table engine
    doc_ids = [d.id for d in db.query(Document.id).all()]
    agg = make_aggregate_questions(df, holdout=HOLDOUT)
    correct, details, tlat = 0, [], []
    for item in agg:
        t0 = time.perf_counter()
        ans = tabular.answer_table_question(db, item["q"], doc_ids)
        tlat.append((time.perf_counter() - t0) * 1000)
        got = None
        if ans is not None:
            if item.get("kind") == "top_group" or isinstance(item["answer"], str):
                got = ans.groups[0][0] if ans.groups else None
            else:
                got = ans.value
        ok = got is not None and (got == item["answer"] if isinstance(item["answer"], str)
                                  else abs(float(got) - float(item["answer"])) < 0.01)
        correct += ok
        details.append({"q": item["q"], "expected": item["answer"], "got": got, "ok": bool(ok)})
    report["table_engine"] = {
        "planner": "llm" if os.environ.get("GEMINI_API_KEY") else "heuristic",
        "n": len(agg), "exact_accuracy": round(correct / len(agg), 4),
        "latency_ms": {"p50": round(pct(tlat[1:], 0.5), 1), "p95": round(pct(tlat[1:], 0.95), 1)},
        "details": details,
    }
    # the table engine must stay out of lookups and policy questions
    hijacked = [q.text for q in queries if tabular.answer_table_question(db, q.text, doc_ids) is not None]
    report["table_engine"]["false_triggers"] = {"n": len(queries), "count": len(hijacked), "examples": hijacked[:10]}
    report["chunks_in_db"] = db.query(func.count(DocumentChunk.id)).scalar()
    report["hybrid_misses"] = misses

    out = Path(__file__).parent
    suffix = "_holdout" if HOLDOUT else ""
    (out / f"results{suffix}.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    (out / f"RESULTS{suffix}.md").write_text(render_markdown(report), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(render_markdown(report))


def render_markdown(r: dict) -> str:
    s = r["systems"]
    names = ["v1_original", "vector_only", "hybrid"]
    lines = [
        "# Benchmark results" + (" - held-out questions" if r.get("holdout") else " - tuning questions"),
        "",
        f"Generated by `python -m eval.benchmark` on a synthetic workspace: {r['dataset']['rows']:,} employee rows "
        f"(CSV) + a {r['dataset']['policy_pages']}-page policy handbook (PDF), {r['dataset']['queries']} labelled "
        "questions. Embeddings: all-MiniLM-L6-v2 on a 4-thread laptop CPU. Database: PostgreSQL 18. Top-k = 8.",
        "",
        "## Retrieval (answerable questions)",
        "",
        "| | " + " | ".join(names) + " |",
        "|---|" + "---:|" * len(names),
    ]
    for metric in ["recall@1", "recall@5", "mrr"]:
        lines.append(f"| {metric} | " + " | ".join(f"{s[n]['overall'][metric]:.1%}" if metric != "mrr"
                                                   else f"{s[n]['overall'][metric]:.3f}" for n in names) + " |")
    lines.append("| unanswerable questions correctly refused | " + " | ".join(
        f"{s[n]['by_category']['unanswerable']['correctly_rejected']:.1%}" for n in names) + " |")
    lines.append("| answerable questions wrongly refused | " + " | ".join(
        f"{s[n]['overall']['wrongly_rejected']:.1%}" for n in names) + " |")
    lines.append("| latency p50 / p95 (ms) | " + " | ".join(
        f"{s[n]['latency_ms']['p50']:.0f} / {s[n]['latency_ms']['p95']:.0f}" for n in names) + " |")
    lines += ["", "## Recall@1 by question type", "", "| type | n | " + " | ".join(names) + " |",
              "|---|---:|" + "---:|" * len(names)]
    for cat, v in s["hybrid"]["by_category"].items():
        if cat == "unanswerable":
            continue
        lines.append(f"| {cat} | {v['n']} | " + " | ".join(f"{s[n]['by_category'][cat]['recall@1']:.1%}" for n in names) + " |")
    t = r["table_engine"]
    lines += [
        "",
        "## Table engine (aggregate questions)",
        "",
        f"{t['n']} aggregate questions (counts, averages, sums, max, median, comparisons, group-bys) with ground truth "
        f"computed directly in pandas. Planner: **{t['planner']}**.",
        "",
        f"- exact-match accuracy: **{t['exact_accuracy']:.1%}** ({round(t['exact_accuracy'] * t['n'])}/{t['n']})",
        f"- latency p50 / p95: {t['latency_ms']['p50']:.0f} / {t['latency_ms']['p95']:.0f} ms",
        f"- wrongly took over a non-aggregate question (lookups, policy, off-topic): "
        f"**{t['false_triggers']['count']} of {t['false_triggers']['n']}**",
        "- RAG alone can't answer these: the LLM only ever sees 8 of the 2,000 rows.",
        "",
        "| question | expected | got | |",
        "|---|---|---|---|",
    ]
    for d in t["details"]:
        lines.append(f"| {d['q']} | {d['expected']} | {d['got']} | {'✓' if d['ok'] else '✗'} |")
    lines += ["", "## Ingestion", "", "| file | chunks | seconds | chunks/sec |", "|---|---:|---:|---:|"]
    for name, v in r["ingestion"].items():
        lines.append(f"| {name} | {v['chunks']:,} | {v['seconds']} | {v['chunks_per_sec']} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
