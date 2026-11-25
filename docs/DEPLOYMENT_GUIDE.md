# Deployment

The API is a single container (FastAPI + embedded Chroma + the embedding model) that needs PostgreSQL and a
persistent disk for uploads and vectors. The frontend is a static build.

## Option 1: one machine with Docker Compose

```bash
git clone <repo> && cd intellidoc
cat > .env <<EOF
SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
GEMINI_API_KEY=            # optional
EOF
docker compose up -d --build
```

The frontend is on port 5173 and the API on 8000. Put a reverse proxy with TLS (Caddy, nginx) in front, then set
`CORS_ORIGINS` and rebuild the frontend with `VITE_API_BASE_URL` pointing at your public API URL.

## Option 2: Render (API + Postgres) and Vercel (frontend)

1. **Render:** New → Blueprint, point it at the repo; it reads `backend/render.yaml`. It creates the Postgres
   database and a Docker web service with a 1 GB disk at `/var/data`. A persistent disk needs a paid instance type;
   on the free type, uploads and vectors disappear on every deploy.
2. Set `CORS_ORIGINS` (your Vercel URL) and optionally `GEMINI_API_KEY` in the Render dashboard.
   `SECRET_KEY` is generated. Migrations run automatically on container start.
3. **Vercel:** import the repo, set the root directory to `frontend`, and add
   `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`. `vercel.json` already rewrites routes to
   `index.html`.
4. Open the Vercel URL. The first visit goes to `/setup` to create the admin account.

## Environment variables

All settings are read from environment variables (or `backend/.env` locally); defaults live in `backend/app/core/config.py`. The ones that matter in production:

| variable | |
|---|---|
| `ENVIRONMENT=production` | refuses to start with a `SECRET_KEY` shorter than 32 characters |
| `SECRET_KEY` | signs JWTs; rotating it signs everyone out |
| `DATABASE_URL` | `postgres://` URLs are accepted |
| `CORS_ORIGINS` | comma-separated frontend origins |
| `TRUST_PROXY_HEADERS=true` | only behind a proxy you control, so rate limiting sees real client IPs |
| `UPLOAD_DIR`, `CHROMA_PERSIST_DIR` | must be on the persistent disk |
| `GEMINI_API_KEY` | optional |

## Operational notes

- **Restarts:** documents that were mid-processing are marked failed on startup with a "re-process" hint instead
  of spinning forever.
- **Scaling:** the rate limiter and Chroma are in-process, so run a single API instance. To scale out, move rate
  limiting to Redis and Chroma to its server mode (or pgvector).
- **Backups:** back up Postgres and the disk together. If only Postgres survives, re-process documents to rebuild
  the vectors.
- **Health:** `GET /api/health` returns 503 when the database is unreachable, suitable for load balancer checks.
