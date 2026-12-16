import unittest
from unittest.mock import patch

from main import app, lifespan


class AppLifespanTests(unittest.IsolatedAsyncioTestCase):
    async def test_initializes_and_clears_shared_services(self):
        embedding_model = object()
        llm = object()
        vector_store = object()
        retriever = object()

        with (
            patch("main.get_embedding_model", return_value=embedding_model) as get_embedding,
            patch("main.get_llm", return_value=llm) as get_llm,
            patch("main.load_or_create_vector_store", return_value=vector_store) as load_store,
            patch("main.create_retriever", return_value=retriever) as make_retriever,
        ):
            async with lifespan(app):
                self.assertTrue(app.state.ready)
                self.assertIs(app.state.embedding_model, embedding_model)
                self.assertIs(app.state.vector_store, vector_store)
                self.assertIs(app.state.retriever, retriever)
                self.assertIs(app.state.llm, llm)

            self.assertFalse(app.state.ready)

        get_embedding.assert_called_once()
        get_llm.assert_called_once()
        load_store.assert_called_once_with(embedding_model)
        make_retriever.assert_called_once_with(vector_store)


if __name__ == "__main__":
    unittest.main()
