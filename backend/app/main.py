from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database.seed import seed_initial_data
from app.database.session import SessionLocal, init_db
from app.routes import api_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("deal-intelligence-agent")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()

    validation = settings.validate_startup()
    logger.info("Deal Intelligence Agent started (provider=%s)", validation["resolved_provider"])
    for warning in validation["warnings"]:
        logger.warning("CONFIG NOTICE: %s", warning)
    yield


app = FastAPI(
    title=settings.app_name,
    description="Intelligent AI Sales & Revenue Copilot powered by Gemini AI and Hindsight Long-Term Memory",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list() or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api")


@app.get("/health")
def health_check():
    validation = settings.validate_startup()
    return {
        "status": "ok",
        "app_name": settings.app_name,
        "resolved_provider": validation["resolved_provider"],
        "gemini_configured": validation["gemini_configured"],
        "hindsight_configured": validation["hindsight_configured"],
        "demo_mode": settings.demo_mode,
        "warnings": validation["warnings"],
    }


if (FRONTEND_DIR / "css").exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
if (FRONTEND_DIR / "js").exists():
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")


@app.get("/")
def serve_frontend():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"message": "Deal Intelligence Agent API is running. Place frontend/index.html to serve UI."}


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        workers=1,
    )
