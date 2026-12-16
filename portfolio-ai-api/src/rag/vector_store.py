"""
Vector database creation.

Creates, loads, and repairs the persistent Chroma vector database.
"""

import hashlib
import json
import logging
import os
import shutil
import tempfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import fcntl

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings

from src.config import EMBEDDING_MODEL, VECTOR_DB_PATH
from src.rag.chunking import CHUNK_OVERLAP, CHUNK_SIZE, chunk_documents
from src.rag.embeddings import get_embedding_model
from src.rag.loader import load_documents

logger = logging.getLogger(__name__)
# Keep LangChain Chroma's existing default collection name so existing indexes
# remain discoverable when the collection is reopened after this deployment.
COLLECTION_NAME = "langchain"


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _knowledge_fingerprint(documents: list[Document]) -> str:
    """Fingerprint corpus and index settings with stable serialization."""

    sources = sorted(
        (
            document.metadata.get("source", ""),
            document.page_content,
        )
        for document in documents
    )
    fingerprint_data = {
        "embedding_model": EMBEDDING_MODEL,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
        "documents": [
            {"source": source, "content": content}
            for source, content in sources
        ],
    }
    serialized = json.dumps(
        fingerprint_data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return _sha256(serialized)


def _chunk_fingerprint(chunk: Document) -> str:
    chunk_data = {
        "source": chunk.metadata.get("source", ""),
        "content": chunk.page_content,
        "metadata": {
            key: value
            for key, value in chunk.metadata.items()
            if key not in {"knowledge_fingerprint", "chunk_fingerprint"}
        },
    }
    serialized = json.dumps(
        chunk_data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return _sha256(serialized)


@contextmanager
def _index_lock(vector_db_path: Path) -> Iterator[None]:
    """Serialize index checks/builds between worker processes on one host."""

    lock_key = hashlib.sha256(str(vector_db_path.resolve()).encode("utf-8")).hexdigest()
    lock_path = Path(tempfile.gettempdir()) / f"portfolio-chroma-{lock_key}.lock"
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def _prepare_chunks() -> tuple[list[Document], str]:
    documents = load_documents()
    if not documents:
        raise RuntimeError("The portfolio knowledge base contains no documents.")

    fingerprint = _knowledge_fingerprint(documents)
    chunks = chunk_documents(documents)
    if not chunks:
        raise RuntimeError("The portfolio knowledge base produced no chunks.")

    for chunk in chunks:
        chunk.metadata["knowledge_fingerprint"] = fingerprint
        chunk.metadata["chunk_fingerprint"] = _chunk_fingerprint(chunk)

    return chunks, fingerprint


def _collection_count(vector_store: Chroma) -> int:
    # Chroma's wrapper does not expose count(); this avoids loading all stored
    # documents just to check that the persisted index is complete.
    return vector_store._collection.count()


def _has_current_chunks(
    vector_store: Chroma,
    chunks: list[Document],
    knowledge_fingerprint: str,
) -> bool:
    """Require every expected chunk fingerprint and no foreign collection rows."""

    if _collection_count(vector_store) != len(chunks):
        return False

    expected = Counter(_chunk_fingerprint(chunk) for chunk in chunks)
    stored = vector_store.get(
        where={"knowledge_fingerprint": knowledge_fingerprint},
        include=["metadatas"],
    )
    stored_fingerprints = Counter(
        metadata.get("chunk_fingerprint")
        for metadata in stored["metadatas"]
        if metadata and metadata.get("chunk_fingerprint")
    )
    return stored_fingerprints == expected


def _build_vector_store(
    chunks: list[Document], embedding_model: OpenAIEmbeddings
) -> Chroma:
    VECTOR_DB_PATH.mkdir(parents=True, exist_ok=True)
    vector_store = Chroma.from_documents(
        documents=chunks,
        embedding=embedding_model,
        collection_name=COLLECTION_NAME,
        persist_directory=str(VECTOR_DB_PATH),
    )

    if _collection_count(vector_store) != len(chunks):
        raise RuntimeError("Chroma did not persist every knowledge chunk.")

    logger.info("Built Chroma index with %s knowledge chunks.", len(chunks))
    return vector_store


def load_or_create_vector_store(embedding_model: OpenAIEmbeddings) -> Chroma:
    """Reuse a complete index or rebuild it from the Markdown knowledge base."""

    chunks, fingerprint = _prepare_chunks()
    VECTOR_DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    with _index_lock(VECTOR_DB_PATH):
        VECTOR_DB_PATH.mkdir(parents=True, exist_ok=True)
        try:
            vector_store = Chroma(
                collection_name=COLLECTION_NAME,
                persist_directory=str(VECTOR_DB_PATH),
                embedding_function=embedding_model,
            )
            if _has_current_chunks(vector_store, chunks, fingerprint):
                logger.info("Loaded persistent Chroma index from %s.", VECTOR_DB_PATH)
                return vector_store

            logger.info("Chroma index is empty, incomplete, or out of date; rebuilding.")
            vector_store.delete_collection()
        except Exception:
            # A failed open usually indicates incomplete local files or a damaged
            # SQLite/HNSW index. The Markdown corpus is the source of truth.
            logger.exception("Could not load the persisted Chroma index; rebuilding it.")
            shutil.rmtree(VECTOR_DB_PATH, ignore_errors=True)

        return _build_vector_store(chunks, embedding_model)

def create_vector_store(
    chunks: list[Document], embedding_model: OpenAIEmbeddings | None = None
) -> Chroma:
    """
    Create a Chroma vector database from a list of document chunks.

    Args:
        chunks: List of chunked LangChain Documents.

    Returns:
        Chroma vector store.
    """

    if not chunks:
        raise ValueError("Cannot build a Chroma index without document chunks.")

    fingerprint = _knowledge_fingerprint(load_documents())
    for chunk in chunks:
        chunk.metadata["knowledge_fingerprint"] = fingerprint
        chunk.metadata["chunk_fingerprint"] = _chunk_fingerprint(chunk)

    embedding_model = embedding_model or get_embedding_model()
    VECTOR_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _index_lock(VECTOR_DB_PATH):
        shutil.rmtree(VECTOR_DB_PATH, ignore_errors=True)
        return _build_vector_store(chunks, embedding_model)


if __name__ == "__main__":
    # Manual test

    documents = load_documents()

    chunks = chunk_documents(documents)

    vector_store = create_vector_store(chunks)

    count = _collection_count(vector_store)

    sample_embedding = vector_store._collection.get(
        limit=1,
        include=["embeddings"],
    )["embeddings"][0]

    dimensions = len(sample_embedding)

    print("\nVector Store created successfully.")
    print(f"Database: {VECTOR_DB_PATH}")
    print(f"Vectors: {count}")
    print(f"Embedding dimensions: {dimensions}")
