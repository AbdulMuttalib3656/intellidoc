# Deployment Guide

This deploys the backend (FastAPI + Postgres) on **Render** (free tier) and
the frontend (React/Vite) on **Vercel** (free tier), using **Google Gemini's
free tier** for AI — no paid services required.

---

## 0. Prerequisites

- A GitHub repo containing this project (push `backend/` and `frontend/` as-is).
- A free [Render](https://render.com) account.
- A free [Vercel](https://vercel.com) account.
- A free Gemini API key: https://aistudio.google.com/app/apikey

---

## 1. Deploy the database + backend on Render

### Option A — using `render.yaml` (recommended, one-click-ish)

1. Push this repo to GitHub.
2. In the Render dashboard: **New > Blueprint**, point it at your repo. Render
   reads `backend/render.yaml` and provisions:
   - A free Postgres database (`edia-postgres`)
   - A free web service (`edia-backend`) with a 1GB persistent disk mounted
     at `/var/data` (for uploaded files + the Chroma vector store, so they
     survive restarts/deploys)
3. Render will prompt you for the env vars marked `sync: false`:
   - `GEMINI_API_KEY` — paste your key from AI Studio
   - `CORS_ORIGINS` — leave as `http://localhost:5173` for now; you'll update
     this after deploying the frontend (step 3)
4. Click **Apply**. Render builds the image, runs `alembic upgrade head`
   (creates all tables), then starts the API.
5. Once live, note your backend URL, e.g. `https://edia-backend.onrender.com`.
   Check `https://edia-backend.onrender.com/api/health` returns `{"status":"ok"}`.

### Option B — manual setup (if you prefer not to use render.yaml)

1. **New > PostgreSQL** → name it, free plan, same region you'll use for the
   web service. Copy the **Internal Database URL**.
2. **New > Web Service** → connect your repo, set:
   - Root directory: `backend`
   - Build command: `pip install -r requirements.txt && alembic upgrade head`
   - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Add a **Disk** (Settings → Disks): mount path `/var/data`, 1GB, free tier.
4. Add environment variables (see `.env.example` for the full list):
   - `DATABASE_URL` = the Internal Database URL, **but change the scheme**
     from `postgres://` to `postgresql+psycopg2://`
   - `SECRET_KEY` = a long random string (`python -c "import secrets; print(secrets.token_urlsafe(48))"`)
   - `GEMINI_API_KEY` = your key
   - `UPLOAD_DIR` = `/var/data/uploads`
   - `CHROMA_PERSIST_DIR` = `/var/data/chroma_store`
   - `ENVIRONMENT` = `production`, `DEBUG` = `false`
   - `CORS_ORIGINS` = (set after step 3 below)
5. Deploy.

> **Why a persistent disk matters**: Render's free web services use an
> ephemeral filesystem — anything written outside a mounted disk is lost on
> every restart/deploy. Uploaded files and the Chroma vector index must live
> on the disk, not the default container filesystem.

> **Free tier cold starts**: Render's free web services spin down after 15
> minutes of inactivity and take ~30-50 seconds to wake up on the next
> request. This is expected and fine for an MVP/demo; upgrade to a paid plan
> to avoid it in real production use.

---

## 2. Deploy the frontend on Vercel

1. In Vercel: **Add New > Project**, import the same GitHub repo.
2. Set **Root Directory** to `frontend`.
3. Framework preset: Vite (auto-detected). Build command `npm run build`,
   output directory `dist` (defaults are fine).
4. Add environment variable:
   - `VITE_API_BASE_URL` = your Render backend URL from step 1 (no trailing
     slash), e.g. `https://edia-backend.onrender.com`
5. Deploy. Note your frontend URL, e.g. `https://edia.vercel.app`.

---

## 3. Connect the two: update CORS

Go back to Render → your backend service → Environment → update:
```
CORS_ORIGINS=https://edia.vercel.app
```
(comma-separate multiple origins if you also test from `localhost:5173`).
Save — Render redeploys automatically.

---

## 4. Create your first admin account

The API has a one-time bootstrap endpoint that only works while the `users`
table is empty:

```bash
curl -X POST https://edia-backend.onrender.com/api/v1/auth/bootstrap-admin \
  -H "Content-Type: application/json" \
  -d '{
        "email": "admin@yourcompany.com",
        "full_name": "Admin User",
        "password": "ChooseAStrongPassword1",
        "role": "admin"
      }'
```

Or visit `https://edia.vercel.app/setup` in the browser, which calls the same
endpoint through the UI.

After this, sign in at `/login`, and use the **Admin panel** (shield icon in
the sidebar) to create accounts for employees.

---

## 5. Smoke test

1. Sign in.
2. Click **Upload documents**, drop in a sample `.xlsx`/`.csv`/`.pdf`.
3. Wait for status to flip from "Processing…" to "Ready" (usually a few
   seconds for small files; the first request after a cold start also pays
   the one-time cost of loading the local embedding model).
4. Ask: `Show details of <a name from your file>`, then a follow-up like
   `What is his/her phone number?`

---

## Local development (no deployment)

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # fill in SECRET_KEY, DATABASE_URL, GEMINI_API_KEY
# Local Postgres: createdb edia  (or use Docker: docker run -p 5432:5432 -e POSTGRES_PASSWORD=postgres postgres:16)
alembic upgrade head
uvicorn app.main:app --reload

# Frontend (new terminal)
cd frontend
npm install
cp .env.example .env.local                           # VITE_API_BASE_URL=http://localhost:8000
npm run dev
```
Visit `http://localhost:5173/setup` to create the first admin account, then
`http://localhost:5173/login`.

---

## Cost summary (all free tier)

| Service              | Plan        | Limits to be aware of                              |
|-----------------------|-------------|------------------------------------------------------|
| Render Postgres       | Free        | 1GB storage, expires after 90 days of inactivity*    |
| Render Web Service    | Free        | Spins down after 15 min idle, 750 hrs/month          |
| Vercel                | Hobby       | Generous bandwidth/build minutes for personal/small projects |
| Google Gemini API     | Free tier   | Per-minute/per-day request quotas (see Google AI Studio for current limits) |
| Local embeddings      | $0          | Runs on the Render instance's CPU, no external calls |

\* Render free Postgres databases are deleted after a period of inactivity —
check Render's current policy before relying on this for anything beyond a
demo/MVP.
