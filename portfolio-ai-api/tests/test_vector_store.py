import multiprocessing
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from langchain_core.documents import Document

from src.rag.vector_store import (
    _chunk_fingerprint,
    _index_lock,
    _knowledge_fingerprint,
    load_or_create_vector_store,
)


class LocalTestEmbeddings:
    def embed_documents(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]

    def embed_query(self, text):
        return [0.1, 0.2, 0.3]


def _record_locked_section(vector_db_path: str, event_path: str, barrier) -> None:
    barrier.wait(timeout=5)
    with _index_lock(Path(vector_db_path)):
        with open(event_path, "a", encoding="utf-8") as events:
            events.write("enter\n")
        time.sleep(0.05)
        with open(event_path, "a", encoding="utf-8") as events:
            events.write("exit\n")


class VectorStoreStartupTests(unittest.TestCase):
    def setUp(self):
        self.fingerprint = "current-knowledge"
        self.chunks = [
            Document(
                page_content="Portfolio knowledge",
                metadata={
                    "source": "portfolio.md",
                    "knowledge_fingerprint": self.fingerprint,
                },
            )
        ]
        self.chunks[0].metadata["chunk_fingerprint"] = _chunk_fingerprint(self.chunks[0])
        self.store = Mock()
        self.store._collection.count.return_value = 1
        self.store.get.return_value = {
            "metadatas": [{"chunk_fingerprint": self.chunks[0].metadata["chunk_fingerprint"]}]
        }

    def test_knowledge_fingerprint_is_order_independent(self):
        documents = [
            Document(page_content="A", metadata={"source": "a.md"}),
            Document(page_content="B", metadata={"source": "b.md"}),
        ]

        self.assertEqual(
            _knowledge_fingerprint(documents),
            _knowledge_fingerprint(list(reversed(documents))),
        )

    def test_knowledge_fingerprint_tracks_embedding_and_chunk_settings(self):
        documents = [Document(page_content="A", metadata={"source": "a.md"})]
        baseline = _knowledge_fingerprint(documents)

        with patch("src.rag.vector_store.EMBEDDING_MODEL", "different-model"):
            model_changed = _knowledge_fingerprint(documents)
        with patch("src.rag.vector_store.CHUNK_SIZE", 1200):
            chunk_size_changed = _knowledge_fingerprint(documents)
        with patch("src.rag.vector_store.CHUNK_OVERLAP", 100):
            overlap_changed = _knowledge_fingerprint(documents)

        self.assertNotEqual(baseline, model_changed)
        self.assertNotEqual(baseline, chunk_size_changed)
        self.assertNotEqual(baseline, overlap_changed)

    def test_reuses_complete_current_index(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch("src.rag.vector_store.VECTOR_DB_PATH", Path(temporary_directory)),
                patch(
                    "src.rag.vector_store._prepare_chunks",
                    return_value=(self.chunks, self.fingerprint),
                ),
                patch("src.rag.vector_store.Chroma", return_value=self.store) as chroma,
                patch("src.rag.vector_store._collection_count", return_value=1),
            ):
                result = load_or_create_vector_store(Mock())

        self.assertIs(result, self.store)
        chroma.from_documents.assert_not_called()

    def test_rebuilds_empty_index(self):
        self.store.get.return_value = {"metadatas": []}
        rebuilt_store = Mock()

        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch("src.rag.vector_store.VECTOR_DB_PATH", Path(temporary_directory)),
                patch(
                    "src.rag.vector_store._prepare_chunks",
                    return_value=(self.chunks, self.fingerprint),
                ),
                patch("src.rag.vector_store.Chroma", return_value=self.store) as chroma,
                patch(
                    "src.rag.vector_store._collection_count", side_effect=[0, 1]
                ),
            ):
                chroma.from_documents.return_value = rebuilt_store
                result = load_or_create_vector_store(Mock())

        self.assertIs(result, rebuilt_store)
        self.store.delete_collection.assert_called_once()
        chroma.from_documents.assert_called_once()
        self.assertEqual(
            self.chunks[0].metadata["knowledge_fingerprint"], self.fingerprint
        )

    def test_rebuilds_index_with_stale_or_mixed_chunks(self):
        self.store.get.return_value = {
            "metadatas": [
                {"chunk_fingerprint": self.chunks[0].metadata["chunk_fingerprint"]}
            ]
        }
        mixed_chunks = self.chunks + [
            Document(
                page_content="Another current chunk",
                metadata={
                    "source": "portfolio.md",
                    "knowledge_fingerprint": self.fingerprint,
                },
            )
        ]
        mixed_chunks[1].metadata["chunk_fingerprint"] = _chunk_fingerprint(
            mixed_chunks[1]
        )
        rebuilt_store = Mock()

        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch("src.rag.vector_store.VECTOR_DB_PATH", Path(temporary_directory)),
                patch(
                    "src.rag.vector_store._prepare_chunks",
                    return_value=(mixed_chunks, self.fingerprint),
                ),
                patch("src.rag.vector_store.Chroma", return_value=self.store) as chroma,
                patch("src.rag.vector_store._collection_count", side_effect=[2, 2]),
            ):
                chroma.from_documents.return_value = rebuilt_store
                result = load_or_create_vector_store(Mock())

        self.assertIs(result, rebuilt_store)
        self.store.delete_collection.assert_called_once()
        chroma.from_documents.assert_called_once()

    def test_index_lock_serializes_worker_processes(self):
        context = multiprocessing.get_context("spawn")
        barrier = context.Barrier(2)

        with tempfile.TemporaryDirectory() as temporary_directory:
            vector_db_path = str(Path(temporary_directory) / "vector_db")
            event_path = str(Path(temporary_directory) / "events.txt")
            processes = [
                context.Process(
                    target=_record_locked_section,
                    args=(vector_db_path, event_path, barrier),
                )
                for _ in range(2)
            ]
            for process in processes:
                process.start()
            for process in processes:
                process.join(timeout=10)

            self.assertTrue(all(not process.is_alive() for process in processes))
            self.assertEqual([process.exitcode for process in processes], [0, 0])
            events = Path(event_path).read_text(encoding="utf-8").splitlines()

        self.assertEqual(events, ["enter", "exit", "enter", "exit"])

    def test_rebuilds_corrupt_index(self):
        rebuilt_store = Mock()

        with tempfile.TemporaryDirectory() as temporary_directory:
            vector_path = Path(temporary_directory) / "vector_db"
            vector_path.mkdir()
            (vector_path / "corrupt.sqlite3").write_text("broken", encoding="utf-8")
            with (
                patch("src.rag.vector_store.VECTOR_DB_PATH", vector_path),
                patch(
                    "src.rag.vector_store._prepare_chunks",
                    return_value=(self.chunks, self.fingerprint),
                ),
                patch("src.rag.vector_store.Chroma", side_effect=RuntimeError("corrupt")) as chroma,
                patch("src.rag.vector_store._collection_count", return_value=1),
            ):
                chroma.from_documents.return_value = rebuilt_store
                result = load_or_create_vector_store(Mock())

            self.assertTrue(vector_path.exists())
            self.assertFalse((vector_path / "corrupt.sqlite3").exists())

        self.assertIs(result, rebuilt_store)
        chroma.from_documents.assert_called_once()

    def test_persists_and_reopens_a_local_chroma_index(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory)
            with (
                patch("src.rag.vector_store.VECTOR_DB_PATH", path),
                patch(
                    "src.rag.vector_store._prepare_chunks",
                    return_value=(self.chunks, self.fingerprint),
                ),
            ):
                first_store = load_or_create_vector_store(LocalTestEmbeddings())
                reopened_store = load_or_create_vector_store(LocalTestEmbeddings())

        self.assertEqual(first_store._collection.count(), 1)
        self.assertEqual(reopened_store._collection.count(), 1)
        self.assertEqual(
            reopened_store.get(
                where={"knowledge_fingerprint": self.fingerprint}, limit=1
            )["ids"],
            first_store.get(
                where={"knowledge_fingerprint": self.fingerprint}, limit=1
            )["ids"],
        )


if __name__ == "__main__":
    unittest.main()
