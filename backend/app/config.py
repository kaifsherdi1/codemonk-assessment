"""Central settings, read once from environment variables / backend/.env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")   # Chroma: no usage telemetry


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else (BACKEND_DIR / p).resolve()


DATA_DIR = _path(os.getenv("DATA_DIR", "./data"))
UPLOAD_DIR = DATA_DIR / "uploads"
SQLITE_PATH = DATA_DIR / "app.db"
DUCKDB_PATH = DATA_DIR / "tables.duckdb"
CHROMA_DIR = DATA_DIR / "chroma"

for d in (DATA_DIR, UPLOAD_DIR, CHROMA_DIR):
    d.mkdir(parents=True, exist_ok=True)

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
# How much Gemini "thinks" per call. The model defaults made answers take 30-300 s.
# Gemini 3+ models use a level (minimal / low / medium / high); Gemini 2.x models use a token budget.
# Set the level to "default" or the budget to -1 to keep the model's own default.
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "low").strip().lower()
GEMINI_THINKING_BUDGET = int(os.getenv("GEMINI_THINKING_BUDGET", "1024"))
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")

# How many earlier messages of a chat are sent to the LLM as memory.
HISTORY_MESSAGES = int(os.getenv("HISTORY_MESSAGES", "30"))
# Safety limit on agent steps (LLM call -> tools -> LLM call ...).
MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "8"))
