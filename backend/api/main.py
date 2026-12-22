"""
Production FastAPI Application Factory & Lifespan Manager for the
AI Wildlife Monitoring System with Long-Endurance Drone & BMS.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text

from api.dependencies import verify_api_key
from api.routers import (
    auth as auth_router,
    battery as battery_router,
    cameras as cameras_router,
    inference as inference_router,
    intelligence as intelligence_router,
    reports_models as reports_models_router,
    threats as threats_router,
)
from api.routes import dashboard_api, health
from database.database import engine, init_db, session_scope
from database.models import Camera, CameraType
from services.auth_service import ensure_default_users
from services.bms_service import bms_service
from services.camera_pipeline import pipeline_manager
from services.job_service import job_service
from services.scheduler_service import scheduler_service
from utils.config_loader import load_config
from utils.logger import get_logger

logger = get_logger(__name__)

# Register optional modular Ground Control Station (GCS) package from repository root
_REPO_ROOT = Path(__file__).resolve().parents[2]
if (_REPO_ROOT / "GCS").is_dir() and str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_gcs_router = None
try:
    import GCS.backend.models  # noqa: F401 - register additive GCS ORM tables on Base
    from GCS.backend.router import router as _gcs_router  # type: ignore
except Exception as _gcs_exc:
    logger.info(f"Optional GCS module not mounted: {_gcs_exc}")

_chatbot_router = None
try:
    import app.chatbot.conversation_memory  # noqa: F401 - register chatbot_messages table on Base
    from app.chatbot.routes import router as _chatbot_router
except Exception as _chat_exc:
    logger.info(f"Optional DroneAI Chatbot module not mounted: {_chat_exc}")


def _ensure_schema_columns() -> None:
    """Safely adds newer columns on existing databases before full Alembic upgrade."""
    try:
        with engine.begin() as conn:
            insp = inspect(conn)
            if "cameras" in insp.get_table_names():
                cols = {c["name"] for c in insp.get_columns("cameras")}
                if "meters_per_pixel" not in cols:
                    conn.execute(text("ALTER TABLE cameras ADD COLUMN meters_per_pixel FLOAT DEFAULT 0.05"))
                if "status" not in cols:
                    conn.execute(text("ALTER TABLE cameras ADD COLUMN status VARCHAR(32) DEFAULT 'stopped'"))
    except Exception as exc:
        logger.warning(f"Schema column check warning: {exc}")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting AI Wildlife Monitoring & Drone BMS Backend...")
    init_db()
    _ensure_schema_columns()
    with session_scope() as db:
        ensure_default_users(db)

    try:
        pipeline_manager.set_event_loop(asyncio.get_running_loop())
        pipeline_manager.startup_load()
    except Exception as exc:
        logger.warning(f"YOLO startup model load skipped/failed (will lazy-load or mock): {exc}")

    # Auto-register and start laptop USB webcam when configured as default source
    try:
        cfg = load_config()
        vs = cfg.get("video_sources", {})
        usb_cfg = vs.get("usb", {})
        usb_idx = str(usb_cfg.get("device_index", 0))
        with session_scope() as db:
            usb_cam = db.query(Camera).filter(Camera.camera_id == "usb_0").first()
            if usb_cam is None:
                usb_cam = Camera(
                    camera_id="usb_0",
                    name="Laptop Webcam (/dev/video0)",
                    camera_type=CameraType.USB,
                    url=usb_idx,
                    fps=float(usb_cfg.get("fps", 30.0)),
                    resolution_w=int(usb_cfg.get("width", 640)),
                    resolution_h=int(usb_cfg.get("height", 480)),
                    meters_per_pixel=0.05,
                    status="stopped",
                    is_active=True,
                )
                db.add(usb_cam)
                db.commit()

        in_pytest = bool(os.getenv("PYTEST_CURRENT_TEST"))
        in_prod = os.getenv("ENVIRONMENT", "").lower() == "production"
        disable_cam = os.getenv("DISABLE_CAMERA_AUTOSTART", "false").lower() == "true"
        if str(vs.get("default", "")).lower() == "usb" and not in_pytest and not in_prod and not disable_cam:
            logger.info("Auto-starting Laptop Webcam pipeline (camera_id='usb_0')...")
            pipeline_manager.start_camera("usb_0")
    except Exception as exc:
        logger.warning(f"Laptop camera auto-start skipped: {exc}")

    bms_service.start_mqtt_subscriber()
    scheduler_service.start()
    if not os.getenv("PYTEST_CURRENT_TEST"):
        try:
            from app.chatbot.llm_provider import llm_provider

            if llm_provider.is_configured:
                await llm_provider.verify_connection()
        except Exception as exc:
            logger.debug(f"Initial chatbot LLM verify skipped: {exc}")
    yield

    logger.info("Shutting down AI Wildlife Monitoring & Drone BMS Backend...")
    pipeline_manager.stop_all()
    job_service.shutdown()
    bms_service.stop_mqtt_subscriber()
    scheduler_service.shutdown()


def _error_payload(status_code: int, code: str, message: str, details: Any = None) -> Dict[str, Any]:
    return {
        "error": True,
        "status_code": status_code,
        "code": code,
        "message": message,
        "detail": message,
        "details": details,
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


def _parse_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000")
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    return origins or ["http://localhost:5173"]


def create_app() -> FastAPI:
    application = FastAPI(
        title="AI Wildlife Monitoring & Long-Endurance Drone BMS API",
        description=(
            "Production FastAPI backend combining YOLOv11/v8 wildlife detection, persistent ByteTrack tracking, "
            "LSTM/Transformer + heuristic behavior recognition, Isolation Forest anomaly detection, multi-channel "
            "alerts, PDF/CSV scheduled reporting, and ESP32-S3 (BQ76930 + INA228) 4S2P BMS telemetry & endurance prediction."
        ),
        version="2.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    cors_regex = os.getenv("CORS_ORIGIN_REGEX", "").strip() or None
    application.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_cors_origins(),
        allow_origin_regex=cors_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                status_code=exc.status_code,
                code=f"http_{exc.status_code}",
                message=str(exc.detail),
            ),
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_error_payload(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="validation_error",
                message="Request validation failed.",
                details=exc.errors(),
            ),
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception(f"Unhandled server error: {exc}")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_payload(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                code="internal_server_error",
                message="An unexpected internal server error occurred.",
            ),
        )

    @application.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        logger.debug(f"{request.method} {request.url.path} -> {response.status_code} ({elapsed_ms:.1f}ms)")
        return response

    # Public routes (health & authentication)
    application.include_router(health.router)
    application.include_router(auth_router.router)

    # Feature routers (dual-protected via Bearer JWT or X-API-Key)
    application.include_router(inference_router.router)
    application.include_router(cameras_router.router)
    application.include_router(intelligence_router.router)
    application.include_router(reports_models_router.router)
    application.include_router(battery_router.router)
    application.include_router(threats_router.router)
    if _gcs_router is not None:
        application.include_router(_gcs_router)
    if _chatbot_router is not None:
        application.include_router(_chatbot_router)

    # Legacy frontend dashboard helper endpoints (/overview, /analytics, /media, /live/frame, /settings, etc.)
    auth_deps = [Depends(verify_api_key)]
    application.include_router(dashboard_api.router, dependencies=auth_deps)

    # Static artifacts
    for folder in ("outputs", "datasets"):
        os.makedirs(folder, exist_ok=True)
        application.mount(f"/{folder}", StaticFiles(directory=folder), name=folder)

    return application


app = create_app()
