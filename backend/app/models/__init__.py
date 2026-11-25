"""
Import all models here so Alembic's autogenerate and Base.metadata.create_all
can discover every table. Anything not imported here is invisible to the ORM.
"""
from app.models.chat import ChatMessage, ChatSession  # noqa: F401
from app.models.document import Document, DocumentChunk  # noqa: F401
from app.models.user import User  # noqa: F401
