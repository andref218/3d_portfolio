import unittest

from src.rag.loader import load_documents


class KnowledgeLoaderTests(unittest.TestCase):
    def test_loads_customer_support_project_document(self):
        documents = load_documents()
        sources = {document.metadata["source"] for document in documents}

        self.assertEqual(len(documents), 14)
        self.assertTrue(
            any(source.endswith("llama_3_2_customer_support_fine_tuning.md") for source in sources)
        )


if __name__ == "__main__":
    unittest.main()
