from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import config, db, llm
from .routers import chats, files

app = FastAPI(title="Multi-Source Chat Assistant", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[config.FRONTEND_ORIGIN, "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

db.init_db()
app.include_router(chats.router)
app.include_router(files.router)


@app.get("/api/health")
def health():
    models = [m for _, m in llm.candidates()]
    return {
        "status": "ok",
        "llm_provider": config.LLM_PROVIDER,
        "llm_model": models[0] if models else None,
        "llm_backup": f"{len(models) - 1} more" if len(models) > 1 else None,
        "llm_models": models,
        "llm_rate_limited": llm.cooling_down(),
        "llm_configured": bool(models),
        "web_search_available": bool(config.TAVILY_API_KEY),
    }


# Optional: serve the built frontend (npm run build) from the same server.
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="frontend")
