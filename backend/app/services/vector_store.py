"""
Vector store service — thin wrapper around a local, persistent ChromaDB
collection. Chroma handles the actual vector index; we just own the
embed-then-upsert and embed-then-query glue, plus translating Chroma's
results into something the retrieval service can use.

Each chunk's vector_id (stored on DocumentChunk in Postgres) is the same
string used as the Chroma document id, so the two stores stay in lockstep
and we can always go from a vector hit back to the full Postgres row.
"""
from functools import lru_cache

import chromadb

from app.core.config import settings
from app.core.logging_config import get_logger
from app.services.embeddings import get_embedder

logger = get_logger(__name__)

_COLLECTION_NAME = "document_chunks"


@lru_cache
def get_chroma_client() -> chromadb.ClientAPI:
    return chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIR)


def get_collection():
    client = get_chroma_client()
    return client.get_or_create_collection(name=_COLLECTION_NAME, metadata={"hnsw:space": "cosine"})


def add_chunks(vector_ids: list[str], texts: list[str], metadatas: list[dict]) -> None:
    """Embed and upsert a batch of chunks into the vector store."""
    if not vector_ids:
        return
    embedder = get_embedder()
    vectors = embedder.embed(texts)
    collection = get_collection()
    collection.upsert(ids=vector_ids, embeddings=vectors, documents=texts, metadatas=metadatas)
    logger.info("Indexed %d chunks into vector store", len(vector_ids))


def query_similar(query_text: str, top_k: int = 8, where: dict | None = None) -> list[dict]:
    """Returns a list of {id, document, metadata, distance} sorted by relevance."""
    embedder = get_embedder()
    query_vector = embedder.embed([query_text])[0]
    collection = get_collection()
    results = collection.query(
        query_embeddings=[query_vector],
        n_results=top_k,
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    output: list[dict] = []
    ids = results.get("ids", [[]])[0]
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    dists = results.get("distances", [[]])[0]
    for i in range(len(ids)):
        output.append({"id": ids[i], "document": docs[i], "metadata": metas[i], "distance": dists[i]})
    return output


def delete_by_document(document_id: str) -> None:
    collection = get_collection()
    collection.delete(where={"document_id": document_id})
    logger.info("Removed vectors for document %s", document_id)
