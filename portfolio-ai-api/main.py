"""
FastAPI application for the Portfolio AI Assistant.
"""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from src.api.schemas import ChatRequest, ChatResponse
from src.config import VECTOR_DB_PATH
from src.llm.client import get_llm
from src.rag.answer import answer
from src.rag.embeddings import get_embedding_model
from src.rag.retriever import create_retriever
from src.rag.vector_store import load_or_create_vector_store
from src.security.rate_limit import limiter

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize shared clients and the persistent retriever once per worker."""

    app.state.ready = False
    embedding_model: OpenAIEmbeddings = get_embedding_model()
    llm: ChatOpenAI = get_llm()
    vector_store = load_or_create_vector_store(embedding_model)

    app.state.embedding_model = embedding_model
    app.state.vector_store = vector_store
    app.state.retriever = create_retriever(vector_store)
    app.state.llm = llm
    app.state.ready = True
    logger.info("Portfolio AI API is ready; Chroma data path: %s", VECTOR_DB_PATH)

    try:
        yield
    finally:
        app.state.ready = False


app = FastAPI(
    title="Portfolio AI API",
    description="RAG-powered AI assistant for André Fonseca's portfolio.",
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(
    RateLimitExceeded,
    _rate_limit_exceeded_handler,
)

"""
Configure CORS to allow requests from the frontend application.
"""
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "https://andref218.github.io",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
def health(request: Request) -> dict[str, str | bool]:
    """
    Health check endpoint used to verify that the API is running.
    """
    if not getattr(request.app.state, "ready", False):
        raise HTTPException(status_code=503, detail="AI assistant is not ready.")
    return {"status": "ok", "ready": True}

@app.post("/chat", response_model=ChatResponse)
@limiter.limit("20/hour")
def chat(request: Request, body: ChatRequest) -> ChatResponse:
    """
    Answer a user question using the RAG pipeline.
    """

    response = answer(
        body.question,
        retriever=request.app.state.retriever,
        llm=request.app.state.llm,
    )

    return ChatResponse(answer=response)
