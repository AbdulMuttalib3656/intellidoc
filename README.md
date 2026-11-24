# Enterprise Document Intelligence Assistant

Upload Excel, CSV, and PDF documents and chat with them in plain English.
Answers are grounded only in what's actually been uploaded — if the data
isn't there, the assistant says so instead of guessing.

```
Frontend (React, Vercel)
        ↓ REST/JSON
FastAPI Backend (Render)
        ↓
PostgreSQL  ←→  Document Processing (Pandas + PyMuPDF)  ←→  Chroma (vectors)
        ↓
Gemini API (answer generation only — never touches the DB directly)
```

## What's in this repo

```
edia/
├── backend/            FastAPI app, PostgreSQL models, RAG pipeline
│   ├── app/
│   │   ├── api/         route handlers (auth, documents, chat, search)
│   │   ├── core/        config, security, logging
│   │   ├── db/          SQLAlchemy session
│   │   ├── models/      ORM models (User, Document, DocumentChunk, ChatSession, ChatMessage)
│   │   ├── schemas/     Pydantic request/response models
│   │   ├── services/    extraction, embeddings, vector store, retrieval,
│   │   │                context resolution, LLM integration, ingestion pipeline
│   │   └── utils/       file validation, rate limiting
│   ├── alembic/         database migrations
│   ├── tests/           unit tests (context resolver, etc.)
│   ├── requirements.txt
│   ├── render.yaml      one-click Render deployment blueprint
│   └── .env.example
├── frontend/            React + Vite single-page app
│   ├── src/
│   │   ├── components/  Sidebar, MessageBubble, Composer, UploadPanel
│   │   ├── pages/       Login, Setup, Chat, Admin
│   │   ├── context/     Auth + Theme React contexts
│   │   ├── services/    API client (auth, documents, chat)
│   │   └── styles/      design tokens (light/dark mode)
│   ├── vercel.json
│   └── .env.example
└── docs/
    ├── API_DOCUMENTATION.md
    ├── DATABASE_SCHEMA.md
    └── DEPLOYMENT_GUIDE.md
```

## Core capabilities

- **Auth**: email/password login, JWT access + refresh tokens, admin/user
  roles, admin-only user creation, bcrypt password hashing.
- **Upload**: multi-file PDF/XLSX/XLS/CSV upload with extension + magic-byte
  validation, size limits, and randomized storage filenames (no path
  traversal, no trusting user-supplied names).
- **Processing**: Pandas reads every sheet of Excel/CSV files row-by-row;
  PyMuPDF reads PDF text page-by-page. Each row/paragraph becomes a
  retrievable "chunk" stored in Postgres *and* embedded into a local Chroma
  vector index.
- **Hybrid retrieval (RAG)**: every query runs both an exact/structured
  search (Postgres full-text + JSONB field matching — reliable for IDs,
  phone numbers, codes) and a semantic vector search (Chroma — good for
  natural language), then merges and ranks the results.
- **Conversational follow-ups**: a lightweight, rule-based context resolver
  tracks the last-discussed person/record per conversation, so "What is his
  phone number?" after "Show details of Ravi Kumar" resolves correctly
  without needing another LLM call.
- **Grounded answers**: Gemini only ever sees the specific retrieved records
  for the current question — never the open internet, never raw DB access.
  If retrieval finds nothing, the no-match message is returned directly
  without calling the LLM at all, so there's no chance to hallucinate from
  an empty context.
- **UI**: ChatGPT-style three-pane layout (sessions sidebar, transcript,
  composer), source citation chips on every grounded answer, drag-and-drop
  upload panel with live processing status, dark/light mode, responsive
  down to mobile with a collapsible sidebar drawer.

## Why these specific free-tier choices

| Concern              | Choice                          | Why |
|-----------------------|----------------------------------|-----|
| LLM                   | Google Gemini (`gemini-2.5-flash`) | Generous free tier, no OpenAI dependency |
| Embeddings            | `sentence-transformers` (local)  | Zero API calls, zero cost, no rate limits — set `EMBEDDING_PROVIDER=gemini` in `.env` to switch if preferred |
| Vector store          | ChromaDB (embedded, file-based)  | No separate server/service to pay for or manage |
| Database              | PostgreSQL (Render free tier)    | Required by the spec; free tier is sufficient for an MVP |
| Backend host          | Render free web service          | Free tier, persistent disk add-on covers file + vector storage |
| Frontend host         | Vercel free (Hobby) tier         | Zero-config Vite/React deploys |

See `docs/DEPLOYMENT_GUIDE.md` for the full free-tier limits and setup steps.

## Quick start (local)

```bash
# 1. Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # fill in SECRET_KEY, DATABASE_URL, GEMINI_API_KEY
alembic upgrade head
uvicorn app.main:app --reload

# 2. Frontend (separate terminal)
cd frontend
npm install
cp .env.example .env.local  # VITE_API_BASE_URL=http://localhost:8000
npm run dev
```

Open `http://localhost:5173/setup` to create the first admin account, then
sign in at `/login`. Full walkthrough, including production deployment to
Render + Vercel, is in `docs/DEPLOYMENT_GUIDE.md`.

## Security notes

- Passwords hashed with bcrypt; JWTs signed with a server-only secret.
- Uploaded files are validated by extension *and* magic bytes (a renamed
  `.exe` won't pass as a `.pdf`), size-capped, and stored under randomized
  filenames — never the user-supplied name.
- Role checks are enforced at the database level (CHECK constraints) and the
  API level (FastAPI dependencies), not just in the UI.
- Per-IP rate limiting on login, uploads, and chat to blunt brute-force and
  abuse.
- The AI layer (`app/services/llm.py`) never queries the database directly
  and is explicitly instructed to answer only from records it's handed —
  this separation is structural, not just a prompt suggestion.

## Known limitations (MVP scope)

- Rate limiting is in-memory, fine for a single backend instance; swap for a
  Redis-backed limiter before scaling to multiple instances.
- The context resolver is rule-based and handles common cases (named
  entities, basic pronouns, "and"/"what about" follow-ups) — it isn't a full
  coreference-resolution model. For ambiguous multi-entity conversations it
  may need a turn of clarification.
- Render's free tier spins down on idle, so the first request after a while
  will be slow (cold start + first-time embedding model load).
