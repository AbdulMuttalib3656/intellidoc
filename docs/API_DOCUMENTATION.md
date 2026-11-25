# API reference

Base URL: `/api/v1`. Interactive docs (OpenAPI) are at `/api/docs` on a running server.
All endpoints except `auth/setup-status`, `auth/bootstrap-admin`, `auth/login` and `auth/refresh` need
`Authorization: Bearer <access_token>`. Errors look like `{"detail": "human readable message"}`.

## Auth

| Method | Path | Notes |
|---|---|---|
| GET | `/auth/setup-status` | `{needs_setup, llm_enabled}`; `needs_setup` is true while there are no users |
| POST | `/auth/bootstrap-admin` | `{email, full_name, password}`; only works once, creates the first admin |
| POST | `/auth/login` | `{email, password}` → `{access_token, refresh_token, user}` |
| POST | `/auth/refresh` | `{refresh_token}` → new token pair. Access tokens are rejected here |
| GET | `/auth/me` | current user |
| POST | `/auth/change-password` | `{current_password, new_password}`; revokes all other sessions, returns new tokens |

Passwords: 8–128 characters with at least one letter and one digit. Access tokens last 30 minutes, refresh tokens
7 days. Every token carries the user's `token_version`; changing the password, deactivating the user or changing
their role bumps it, which invalidates all outstanding tokens.

## Documents

| Method | Path | Notes |
|---|---|---|
| POST | `/documents/upload?visibility=private\|shared` | multipart `files` (up to 20). Each file is validated separately; response is `{uploaded: [...], rejected: [{filename, reason}]}`. Processing continues in the background |
| GET | `/documents?scope=all\|mine\|shared` | your uploads plus shared ones (admins: everything) |
| GET | `/documents/{id}` | status is `pending → processing → completed / failed` |
| GET | `/documents/{id}/preview?offset&limit&q` | the extracted rows / passages, paginated, optional text filter |
| PATCH | `/documents/{id}` | `{visibility?, filename?}`; uploader or admin |
| POST | `/documents/{id}/reprocess` | re-run extraction and indexing |
| DELETE | `/documents/{id}` | removes the file, its rows and its vectors |

Other users' private documents return 404, not 403.

## Chat

| Method | Path | Notes |
|---|---|---|
| POST | `/chat/messages` | `{message, session_id?, document_ids?}` → `{session_id, message}` |
| POST | `/chat/messages/stream` | same body, answered as server-sent events (below) |
| POST | `/chat/messages/{id}/feedback` | `{value: 1 \| -1 \| 0}` (0 clears) |
| GET | `/chat/sessions?q=` | your conversations, newest first, optional title search |
| GET | `/chat/sessions/{id}` | conversation with messages and their sources |
| PATCH | `/chat/sessions/{id}` | `{title}` |
| GET | `/chat/sessions/{id}/export` | Markdown download |
| DELETE | `/chat/sessions/{id}` | |

`session_id` omitted → a new conversation is created. `document_ids` restricts retrieval to those documents.

An assistant message:

```json
{
  "id": "…", "role": "assistant",
  "content": "Priya Nair's phone number is 90080 77889 [1].",
  "answer_mode": "rag",            // rag | table | no_match
  "latency_ms": 1840,
  "feedback": null,
  "sources": [{
    "index": 1, "kind": "record",  // record | passage | computed
    "document_filename": "employees.csv", "source_location": "row 5",
    "row_data": {"Name": "Priya Nair", "Phone": "90080 77889"},
    "match_type": "exact+keyword", "snippet": "…"
  }]
}
```

Only sources cited in the answer are kept; their `index` matches the `[n]` markers in `content`.

### Streaming events

```
event: meta    data: {"session_id": "…", "title": "…", "mode": "rag", "sources": [...]}
event: token   data: {"text": "Priya Nair's phone"}        (repeated)
event: done    data: {"message": { …saved assistant message… }}
event: error   data: {"detail": "…"}
```

## Search

`POST /search` with `{query, field?, document_ids?, limit?}` runs retrieval without the LLM and returns ranked
chunks with `match_type`, `relevance_score` and `elapsed_ms`. `field` keeps only spreadsheet rows that have a column
whose name contains it (e.g. `"phone"`).

## Admin (admin role only)

| Method | Path | Notes |
|---|---|---|
| GET | `/admin/users` | |
| POST | `/admin/users` | `{email, full_name, password, role}` |
| PATCH | `/admin/users/{id}` | `{full_name?, role?, is_active?}`; the last active admin can't be demoted or deactivated |
| POST | `/admin/users/{id}/reset-password` | `{new_password}` |
| GET | `/admin/stats?days=14` | questions, answer modes, no-match rate, p50/p95 latency, feedback, per-day counts, most cited documents |

## Health

`GET /api/health` → `{status, database, llm, version}`; responds 503 if the database is unreachable.
