"""
AI Interview Shadow — FastAPI application entry point.
Self-contained interviewer-side application for real-time
interview transcription and assessment.
"""

from __future__ import annotations
import logging
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.ws.handler import router as ws_router
from app.api.upload import router as upload_router
from app.models.schemas import CompareRequest, CompareResponse
from app.services.comparator import compare_answer_key

# ── Paths ───────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

# ── Logging ─────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(name)-25s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# ── Lifespan ────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info(f"🚀 {settings.APP_NAME} starting...")
    logger.info(f"   Transcription model: {settings.MODEL_TRANSCRIBE}")
    logger.info(f"   Chat model: {settings.MODEL_CHAT}")
    logger.info(f"   Embedding model: {settings.MODEL_EMBED}")
    logger.info(f"   Buffer duration: {settings.BUFFER_DURATION_SECONDS}s")
    api_key = settings.GROQ_API_KEY
    masked = api_key[:8] + "..." + api_key[-4:] if len(api_key) > 12 else "NOT SET"
    logger.info(f"   Groq API Key: {masked}")
    logger.info(f"   Dashboard: http://localhost:8080")
    yield
    logger.info("👋 Shutting down...")


# ── App ─────────────────────────────────────────────────────────
app = FastAPI(
    title="AI Interview Shadow",
    description="Self-contained interviewer-side real-time transcription & assessment",
    version="2.0.0",
    lifespan=lifespan,
)

# Static files (CSS, JS)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Templates
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# WebSocket routes
app.include_router(ws_router)
app.include_router(upload_router)


# ── Page Routes ─────────────────────────────────────────────────

@app.get("/")
async def index(request: Request):
    """Serve the main single-page application."""
    return templates.TemplateResponse(request=request, name="index.html")


# ── REST Endpoints ──────────────────────────────────────────────

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "ai-interview-shadow"}


@app.post("/api/compare", response_model=CompareResponse)
async def compare_endpoint(request: CompareRequest):
    """
    On-demand semantic comparison.
    Compare an answer key against transcript text.
    """
    result = await compare_answer_key(request)
    return result
