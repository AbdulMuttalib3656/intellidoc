# Intellidoc

Ask questions about your spreadsheets and PDFs in plain English. Every answer cites the exact row or page it came
from, totals are computed over the whole sheet rather than guessed by a language model, and when the documents
don't contain the answer, it says so.

![Answering a lookup, a follow-up, an aggregate and a policy question](docs/screenshots/chat.png)

## What it does

- **Look things up.** "Phone number of E1042", "Show details of Priya Nair", "Whose email is ravi@acme.in?"
  Exact identifiers, names (including misspelled ones) and reverse lookups all resolve to the right row.
- **Ask follow-ups.** "And her manager?" knows who you were just asking about.
- **Get totals.** "Average salary by department" or "How many Sales staff are in Pune?" are turned into a
  validated query plan and run with pandas over every row. The model never produces the number.
- **Check policies.** Paraphrased questions ("Can I roll over unused holidays?") find the right PDF page even when
  the wording differs ("carried forward").
- **Know when to stop.** Off-topic questions get "not in your documents" without ever calling the LLM.
- **Share safely.** Documents are private to the uploader unless shared; retrieval enforces that on every query,
  so one person's files can't leak into another's answers.

Around that: token-by-token streaming, a sources panel with the cited rows, document preview, conversation
search/rename/export, thumbs up/down feedback, an admin usage dashboard, user management, and light/dark themes.

## Results

Measured with a reproducible benchmark ([`backend/eval`](backend/eval/README.md)) on a 2,000-row employee CSV plus a
12-page policy handbook, using **held-out questions that were not used for any tuning**:

| | original version | vector search only | **Intellidoc** |
|---|---:|---:|---:|
| Recall@1 (184 answerable questions) | 48.9% | 48.9% | **98.9%** |
| Recall@5 | 52.7% | 52.7% | **99.5%** |
| Exact ID lookups | 0% | 0% | **100%** |
| Misspelled names | 23.3% | 23.3% | **93.3%** |
| Off-topic questions correctly refused | 0% | 0% | **100%** |
| Answerable questions wrongly refused | 0% | 0% | **0%** |
| Retrieval latency, median (4-thread laptop CPU) | 78 ms | 41 ms | 125 ms |

Table engine (aggregate questions, ground truth computed in pandas): **100%** on 54 tuning questions and **71.4%** on
21 held-out questions. All 15 held-out questions containing an aggregate word were correct; the 6 misses were
phrasings with no aggregate word at all ("How big is the Legal team?"). It took over a non-aggregate question
**0 times out of 570**.

The "original version" column is the code this project started from: a single `ILIKE '%<whole question>%'`
plus unfiltered top-8 vector hits.

## How it works

```mermaid
flowchart LR
    UI[React app] -- REST + SSE --> API[FastAPI]
    API --> CR[Follow-up resolver]
    CR --> TE{Aggregate question?}
    TE -- yes --> TQ[Table engine<br/>plan -> validate -> pandas]
    TE -- no --> R[Hybrid retrieval]
    R --> PG[(PostgreSQL<br/>full-text + trigram)]
    R --> CH[(Chroma<br/>MiniLM vectors)]
    R -- nothing relevant --> NM[“Not in your documents”]
    R -- records --> LLM[Gemini<br/>answer with citations]
    TQ --> OUT[Answer + sources]
    LLM --> OUT
```

**Ingestion.** Spreadsheets become one chunk per row (kept as a column→value map); PDFs are packed into ~900-character
passages that never cross a page. Each chunk is stored in Postgres (source of truth, full-text indexed) and embedded
into Chroma.

**Retrieval** fuses four signals with reciprocal rank fusion, restricted to documents the user can read:

1. exact match for identifier-shaped tokens (codes, phone numbers, emails)
2. Postgres full-text search over a stored, GIN-indexed `tsvector`
3. typo tolerance: capitalised words are corrected against each document's vocabulary, plus `pg_trgm` similarity
4. semantic similarity from `all-MiniLM-L6-v2`

A semantic hit counts if it clears an absolute floor *or* clearly beats the rest of the results (top-1 vs top-5
margin). Off-topic questions produce flat score lists, while paraphrases have one clear winner. If no signal
clears its bar, nothing is returned and the LLM isn't called.

**Table engine.** For aggregate questions, a planner (Gemini in JSON mode, or a deterministic heuristic when no key is
set) produces `{metric, column, filters, group_by}`. The plan is validated against the real columns and executed
with pandas. No generated code ever runs.

**Answers** stream over server-sent events: sources first, then tokens, then the saved message. Gemini only sees the
retrieved records, numbered, and must cite them. Without an API key the app still works and shows the matching
records directly.

## Security

- bcrypt passwords, short-lived JWT access tokens with refresh; a per-user token version revokes every session on
  password change, deactivation or role change
- per-query document access control in retrieval, not just in the UI; other users' private files return 404
- uploads streamed to disk with a size cap, checked by extension *and* magic bytes, stored under random names
- rate limiting on login, upload and chat; security headers; request IDs in logs
- prompt instructs the model to ignore instructions found inside documents

## Stack

FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL (full-text, `pg_trgm`) · ChromaDB · sentence-transformers ·
pandas · PyMuPDF · Google Gemini · React 18 · Vite · React Router · Docker · GitHub Actions

## Running it

**Docker (everything):**

```bash
cp backend/.env.example .env      # optional: add GEMINI_API_KEY
docker compose up --build
# open http://localhost:5173 and create the first admin account
```

**Without Docker:**

```bash
# backend (Python 3.11+, PostgreSQL running locally)
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                     # set DATABASE_URL and SECRET_KEY
python -m alembic upgrade head
uvicorn app.main:app --reload

# frontend
cd frontend
npm install
npm run dev                                              # http://localhost:5173
```

API docs are served at `http://localhost:8000/api/docs`.

**Tests and benchmark:**

```bash
cd backend
pytest -q                 # 76 tests; SQLite + offline embedder, no Postgres or API key needed
ruff check .
python -m eval.benchmark  # needs an empty Postgres database, see backend/eval/README.md
```

## Project layout

```
backend/
  app/
    api/          auth, admin, documents, chat (incl. SSE), search
    services/     extraction, ingestion, retrieval, tabular, llm, chat_pipeline, context_resolver
    models/       SQLAlchemy models        schemas/  Pydantic models
  alembic/        migrations (0003 adds the stored tsvector + trigram index)
  eval/           benchmark: dataset generator, runner, results
  tests/          API and unit tests
frontend/src/
  pages/          Chat, Documents, Admin, Settings, sign-in
  components/     app shell, answer + citations, sources drawer, composer, chart
  lib/            API client with token refresh, SSE reader
docs/             API reference, schema, deployment guide
```

## Limitations

- Scanned PDFs need OCR, which isn't implemented; they're rejected with a clear message.
- The rate limiter is in-memory, fine for one instance; multiple replicas would need Redis.
- Aggregate questions are detected by keyword ("how many", "average", "total"…) before any planner runs, so
  phrasings like "How big is the Legal team?" fall through to normal retrieval instead of being computed.
- Embedding on CPU runs at ~40 rows/second on a 4-thread laptop, so a 50k-row sheet takes a while to index.

## Screenshots

| Sources panel | Documents |
|---|---|
| ![Sources](docs/screenshots/sources.png) | ![Documents](docs/screenshots/documents.png) |
| **Admin usage** | **Dark mode** |
| ![Admin](docs/screenshots/admin.png) | ![Dark](docs/screenshots/dark.png) |
