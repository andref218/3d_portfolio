"""
Semantic retrieval.

Loads the Chroma vector database and retrieves the most
relevant document chunks for a user query.
"""

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from src.config import TOP_K


def create_retriever(vector_store: Chroma) -> BaseRetriever:
    """
    Create a retriever from the vector store.

    Returns:
        Configured LangChain retriever.
    """

    return vector_store.as_retriever(
        search_type="similarity",
        search_kwargs={
            "k": TOP_K,
        },
    )


def retrieve(question: str, retriever: BaseRetriever) -> list[Document]:
    """
    Retrieve the most relevant document chunks for a user question.

    Args:
        question: User question.

    Returns:
        List of retrieved documents.
    """

    return retriever.invoke(question)


if __name__ == "__main__":
    # Manual test

    question = input("Question: ")

    from src.rag.embeddings import get_embedding_model
    from src.rag.vector_store import load_or_create_vector_store

    vector_store = load_or_create_vector_store(get_embedding_model())
    documents = retrieve(question, create_retriever(vector_store))

    print(f"\nRetrieved {len(documents)} chunks.\n")

    for index, document in enumerate(documents, start=1):

        print("=" * 80)
        print(f"Rank #{index}")
        print(f"Source: {document.metadata['source']}")

        if "h1" in document.metadata:
            print(f"H1: {document.metadata['h1']}")

        if "h2" in document.metadata:
            print(f"H2: {document.metadata['h2']}")

        if "h3" in document.metadata:
            print(f"H3: {document.metadata['h3']}")

        print("\nChunk:\n")
        print(document.page_content)
        print()
