# Database Schema

PostgreSQL. All tables use UUID primary keys. Migrations are managed with
Alembic (`backend/alembic/versions/0001_initial.py`). This document describes
the schema as a reference — the migration file is the source of truth.

## Entity overview

```
users 1───* documents 1───* document_chunks
users 1───* chat_sessions 1───* chat_messages
```

## `users`

| Column          | Type         | Notes                                  |
|-----------------|--------------|-----------------------------------------|
| id              | UUID PK      | default gen_random_uuid() (app-side)   |
| email           | varchar(255) | unique, indexed                        |
| full_name       | varchar(255) |                                         |
| hashed_password | varchar(255) | bcrypt hash, never plaintext           |
| role            | varchar(20)  | CHECK IN ('admin','user')              |
| is_active       | boolean      | default true                           |
| created_at      | timestamptz  |                                         |
| updated_at      | timestamptz  |                                         |

## `documents`

One row per uploaded file (PDF/XLSX/XLS/CSV).

| Column           | Type          | Notes                                       |
|------------------|---------------|----------------------------------------------|
| id               | UUID PK       |                                                |
| filename         | varchar(500)  | sanitized original filename, for display     |
| stored_filename  | varchar(500)  | random UUID-based name on disk, unique        |
| file_type        | varchar(10)   | CHECK IN ('pdf','xlsx','xls','csv')           |
| file_size_bytes  | integer       |                                                |
| storage_path     | varchar(1000) | path on disk (or mounted volume on Render)    |
| status           | varchar(20)   | CHECK IN ('pending','processing','completed','failed') |
| error_message    | text, nullable| populated if status = 'failed'                |
| doc_metadata     | jsonb         | sheet names/row counts, PDF page count, etc.  |
| chunk_count      | integer       | number of DocumentChunk rows produced         |
| uploaded_by      | UUID FK       | -> users.id                                   |
| created_at       | timestamptz   |                                                |
| updated_at       | timestamptz   |                                                |

Indexes: `uploaded_by`, `status`.

## `document_chunks`

One row per retrievable unit: one spreadsheet row, or one paragraph-ish text
block from a PDF page. This table is the backbone of both structured search
and the source data fed to the LLM.

| Column          | Type         | Notes                                          |
|-----------------|--------------|--------------------------------------------------|
| id              | UUID PK      |                                                    |
| document_id     | UUID FK      | -> documents.id, ON DELETE CASCADE                |
| chunk_index     | integer      | order within the document                         |
| content         | text         | human/LLM-readable text ("Name: Ravi Kumar\n...") |
| row_data        | jsonb        | structured `{column: value}` for spreadsheet rows; `{}` for PDF text |
| source_location | varchar(255) | e.g. "Sheet1, row 5" or "Page 3"                  |
| vector_id       | varchar(64)  | matching ID in the Chroma vector collection       |
| created_at      | timestamptz  |                                                    |

Indexes:
- `document_id` (btree)
- GIN index on `to_tsvector('english', content)` — full-text search
- GIN index on `row_data` — structured field lookups (employee_id, phone, etc.)

## `chat_sessions`

One row per conversation thread (shown in the sidebar).

| Column        | Type        | Notes                                                |
|---------------|-------------|--------------------------------------------------------|
| id            | UUID PK     |                                                          |
| user_id       | UUID FK     | -> users.id                                             |
| title         | varchar(255)| derived from the first message                         |
| context_state | jsonb       | `{entity_name, last_record}` — powers follow-up resolution |
| created_at    | timestamptz |                                                          |
| updated_at    | timestamptz |                                                          |

## `chat_messages`

One row per turn in a conversation.

| Column           | Type        | Notes                                  |
|------------------|-------------|-------------------------------------------|
| id               | UUID PK     |                                            |
| session_id       | UUID FK     | -> chat_sessions.id, ON DELETE CASCADE    |
| role             | varchar(20) | CHECK IN ('user','assistant')             |
| content          | text        |                                            |
| source_chunk_ids | jsonb (list)| DocumentChunk IDs used to ground the answer; empty for user turns or "no match" answers |
| created_at       | timestamptz |                                            |

## Why a vector store *and* Postgres for chunks?

Embeddings (in Chroma) are good at semantic similarity but unreliable for
exact identifiers (phone numbers, employee IDs) since those aren't
semantically "close" to anything. Postgres full-text + JSONB search handles
exact/substring matches reliably. The retrieval service queries both and
merges results — see `backend/app/services/retrieval.py`.
