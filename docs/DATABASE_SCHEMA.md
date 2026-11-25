# Database schema

PostgreSQL, managed with Alembic (`backend/alembic/versions`). Tests run the same models on SQLite.

```mermaid
erDiagram
    users ||--o{ documents : uploads
    users ||--o{ chat_sessions : owns
    documents ||--o{ document_chunks : "split into"
    chat_sessions ||--o{ chat_messages : contains
```

## users

| column | type | notes |
|---|---|---|
| id | uuid PK | |
| email | varchar(255) unique | stored lowercase |
| full_name | varchar(255) | |
| hashed_password | varchar(255) | bcrypt |
| role | varchar(20) | `admin` or `user` (CHECK) |
| is_active | boolean | |
| token_version | int | bumped to revoke all tokens |
| last_login_at | timestamptz | |
| created_at, updated_at | timestamptz | |

## documents

| column | type | notes |
|---|---|---|
| id | uuid PK | |
| filename | varchar(500) | sanitised display name |
| stored_filename | varchar(500) unique | random name on disk |
| file_type | varchar(10) | `pdf`, `xlsx`, `xls`, `csv` (CHECK) |
| file_size_bytes | int | |
| storage_path | varchar(1000) | |
| status | varchar(20) | `pending`, `processing`, `completed`, `failed` (CHECK, indexed) |
| visibility | varchar(10) | `private` or `shared` (CHECK) |
| error_message | text | why processing failed |
| doc_metadata | json | sheets with columns and row counts, or page count |
| chunk_count | int | |
| processing_ms | int | extraction + embedding time |
| uploaded_by | uuid FK users (indexed) | |

## document_chunks

One spreadsheet row or one PDF passage.

| column | type | notes |
|---|---|---|
| id | uuid PK | |
| document_id | uuid FK documents, cascade (indexed) | |
| chunk_index | int | order within the document |
| content | text | "Column: value" lines, or the passage text |
| content_tsv | tsvector, generated | `to_tsvector('english', content)`, GIN index |
| row_data | jsonb | column → value for rows, `{}` for passages. GIN index |
| sheet_name | varchar(255) | spreadsheets only, used by the table engine |
| source_location | varchar(255) | `Sheet1, row 14` / `row 14` / `Page 3` |
| vector_id | varchar(64) | id of the matching vector in Chroma |

Also a `pg_trgm` GIN index on `content` for typo-tolerant matching (skipped automatically if the extension isn't
available).

## chat_sessions

| column | type | notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid FK users (indexed) | |
| title | varchar(255) | first question, renameable |
| context_state | jsonb | last entity discussed, for follow-ups |

## chat_messages

| column | type | notes |
|---|---|---|
| id | uuid PK | |
| session_id | uuid FK chat_sessions, cascade (indexed) | |
| role | varchar(20) | `user` or `assistant` (CHECK) |
| content | text | |
| sources | jsonb | snapshot of the cited sources |
| source_chunk_ids | json | ids of the cited chunks |
| answer_mode | varchar(20) | `rag`, `table`, `no_match` |
| is_no_match | boolean | |
| latency_ms, retrieval_ms | int | |
| feedback | smallint | 1, -1 or null (CHECK) |
| created_at | timestamptz (indexed) | set by the app, not `now()`, so a question and its answer saved in one transaction keep their order |

The vector store (Chroma) holds one embedding per chunk with `{document_id, chunk_id, filename, source_location}`
metadata. Postgres is the source of truth; the vectors can be rebuilt by re-processing documents.
