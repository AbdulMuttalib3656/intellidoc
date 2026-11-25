"""stored tsvector column + trigram index for fuzzy matching

Revision ID: 0003_search_indexes
Revises: 0002_sharing_analytics
Create Date: 2026-11-25

- content_tsv: precomputed to_tsvector('english', content). Ranking no
  longer re-tokenises every matching row on each query.
- pg_trgm GIN index on content for typo-tolerant matching ("Aarav Kumra").
  Managed hosts that don't allow the extension just skip it; retrieval
  checks at runtime whether it's there.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0003_search_indexes"
down_revision: Union[str, None] = "0002_sharing_analytics"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE document_chunks ADD COLUMN content_tsv tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', content)) STORED"
    )
    op.execute("CREATE INDEX ix_document_chunks_content_tsv ON document_chunks USING gin (content_tsv)")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_content_fts")

    op.execute(
        """
        DO $$
        BEGIN
            CREATE EXTENSION IF NOT EXISTS pg_trgm;
            CREATE INDEX IF NOT EXISTS ix_document_chunks_content_trgm
                ON document_chunks USING gin (content gin_trgm_ops);
        EXCEPTION WHEN insufficient_privilege OR undefined_file THEN
            RAISE NOTICE 'pg_trgm not available, fuzzy matching disabled';
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_content_trgm")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_content_tsv")
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS content_tsv")
    op.execute(
        "CREATE INDEX ix_document_chunks_content_fts ON document_chunks USING gin (to_tsvector('english', content))"
    )
