"""
Thin wrapper around a persistent Chroma collection.

DocumentChunk.vector_id is the Chroma id, and every vector carries its
document_id in metadata so queries can be restricted to the documents the
caller is allowed to see.
"""
from functools import lru_cache

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import settings
from app.core.logging_config import get_logger
from app.services.embeddings import get_embedder

logger = get_logger(__name__)

_COLLECTION_NAME = "document_chunks"


@lru_cache
def get_chroma_client():
    return chromadb.PersistentClient(
        path=settings.CHROMA_PERSIST_DIR,
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def get_collection():
    return get_chroma_client().get_or_create_collection(name=_COLLECTION_NAME, metadata={"hnsw:space": "cosine"})


def add_chunks(vector_ids: list[str], texts: list[str], metadatas: list[dict]) -> None:
    if not vector_ids:
        return
    vectors = get_embedder().embed(texts)
    get_collection().upsert(ids=vector_ids, embeddings=vectors, documents=texts, metadatas=metadatas)


def query_similar(query_text: str, top_k: int, document_ids: list[str] | None = None) -> list[dict]:
    """Returns [{id, metadata, similarity}] best-first. similarity = 1 - cosine distance."""
    if document_ids is not None and not document_ids:
        return []
    collection = get_collection()
    if collection.count() == 0:
        return []

    where = None
    if document_ids:
        where = {"document_id": document_ids[0]} if len(document_ids) == 1 else {"document_id": {"$in": document_ids}}

    query_vector = get_embedder().embed([query_text])[0]
    results = collection.query(
        query_embeddings=[query_vector],
        n_results=min(top_k, collection.count()),
        where=where,
        include=["metadatas", "distances"],
    )
    ids = results.get("ids", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    dists = results.get("distances", [[]])[0]
    return [{"id": ids[i], "metadata": metas[i] or {}, "similarity": 1.0 - float(dists[i])} for i in range(len(ids))]


def delete_by_document(document_id: str) -> None:
    get_collection().delete(where={"document_id": document_id})
