"""
Health API Router.
Provides GET /health (system health diagnostics) and GET /health/records (wildlife health statistics).
"""

import time
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.dependencies import verify_api_key
from database.database import get_db
from database.models import HealthRecord
from health.health_monitor import HealthMonitor

router = APIRouter(prefix="", tags=["Health"])

_health_monitor = HealthMonitor()


def _safe_device_info() -> dict:
    try:
        from utils.device import get_device_info
        return get_device_info()
    except Exception as exc:
        return {"cuda_available": False, "current_device_name": "CPU (ML unloaded)", "note": str(exc)}


@router.get("/")
@router.head("/")
def root_info():
    """Root service endpoint so platform probes (`HEAD /`, `GET /`) return 200 OK."""
    return {
        "service": "AI Wildlife Monitoring, Drone BMS, GCS & Threat Protection API",
        "status": "running",
        "version": "2.0.0",
        "health": "/health",
        "docs": "/docs",
    }


@router.get("/health")
@router.get("/api/health")
def get_system_health(db: Session = Depends(get_db)):
    """Returns system health status: database connectivity, compute device, and timestamp."""
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    return {
        "status": "healthy" if db_ok else "degraded",
        "database_connected": db_ok,
        "device": _safe_device_info(),
        "service": "AI Wildlife Animal Monitoring Backend",
        "version": "1.0.0",
        "timestamp": time.time(),
    }


@router.get("/health/records", dependencies=[Depends(verify_api_key)])
def get_health_records(
    animal_id: Optional[int] = Query(None),
    limit: int = Query(50),
    db: Session = Depends(get_db),
):
    """Returns historical observable health records for tracked animals."""
    q = db.query(HealthRecord)
    if animal_id is not None:
        q = q.filter(HealthRecord.animal_id == animal_id)

    records = q.order_by(HealthRecord.timestamp.desc()).limit(limit).all()

    return [
        {
            "id": r.id,
            "animal_id": r.animal_id,
            "timestamp": r.timestamp.isoformat(),
            "activity_level": round(r.activity_level, 3),
            "stress_index": round(r.stress_index, 3),
            "rest_duration_min": r.rest_duration_min,
            "sleeping_duration_min": r.sleeping_duration_min,
            "feeding_duration_min": r.feeding_duration_min,
            "walking_distance_m": r.walking_distance_m,
            "daily_movement_m": r.daily_movement_m,
            "injury_risk_score": r.injury_risk_score,
            "diagnostics": r.diagnostics,
        }
        for r in records
    ]
