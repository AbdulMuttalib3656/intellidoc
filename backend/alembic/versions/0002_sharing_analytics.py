"""document sharing, persisted citations, answer analytics, token revocation

Revision ID: 0002_sharing_analytics
Revises: 0001_initial
Create Date: 2026-11-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_sharing_analytics"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("documents", sa.Column("visibility", sa.String(10), nullable=False, server_default="private"))
    op.add_column("documents", sa.Column("processing_ms", sa.Integer(), nullable=True))
    op.create_check_constraint("ck_documents_visibility_valid", "documents", "visibility IN ('private', 'shared')")

    op.add_column("document_chunks", sa.Column("sheet_name", sa.String(255), nullable=True))

    op.add_column("chat_messages", sa.Column("sources", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.add_column("chat_messages", sa.Column("answer_mode", sa.String(20), nullable=True))
    op.add_column("chat_messages", sa.Column("is_no_match", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("chat_messages", sa.Column("latency_ms", sa.Integer(), nullable=True))
    op.add_column("chat_messages", sa.Column("retrieval_ms", sa.Integer(), nullable=True))
    op.add_column("chat_messages", sa.Column("feedback", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        "ck_chat_messages_feedback_valid", "chat_messages", "feedback IS NULL OR feedback IN (-1, 1)"
    )
    op.create_index("ix_chat_messages_created_at", "chat_messages", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_chat_messages_created_at", table_name="chat_messages")
    op.drop_constraint("ck_chat_messages_feedback_valid", "chat_messages", type_="check")
    for col in ("feedback", "retrieval_ms", "latency_ms", "is_no_match", "answer_mode", "sources"):
        op.drop_column("chat_messages", col)
    op.drop_column("document_chunks", "sheet_name")
    op.drop_constraint("ck_documents_visibility_valid", "documents", type_="check")
    op.drop_column("documents", "processing_ms")
    op.drop_column("documents", "visibility")
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "token_version")
