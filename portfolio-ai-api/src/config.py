from dotenv import load_dotenv
from os import getenv
from pathlib import Path

load_dotenv()

API_ROOT = Path(__file__).resolve().parents[1]


def _resolve_data_path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else API_ROOT / path

# Embeddings

#Keeping it here temporarily for reference, but we are now using OpenRouter embeddings instead of HuggingFace embeddings.
#EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"

EMBEDDING_MODEL = getenv(
    "EMBEDDING_MODEL",
    "openai/text-embedding-3-small",
)

# Vector Database

VECTOR_DB_PATH = _resolve_data_path(getenv("VECTOR_DB_PATH", "data/vector_db"))

# Retrieval

TOP_K = 4

# LLM

MODEL_NAME = getenv(
    "MODEL_NAME",
    "openrouter/free",
)

TEMPERATURE = 0

OPENROUTER_API_KEY = getenv("OPENROUTER_API_KEY")

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
