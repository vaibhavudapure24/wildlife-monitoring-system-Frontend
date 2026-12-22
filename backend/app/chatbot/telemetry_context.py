"""
Live Drone Telemetry, Mission & Flight History Context Provider for DroneAI Assistant.
Never invents telemetry values; cleanly reports SIMULATION vs HARDWARE vs UNAVAILABLE.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any, Dict

from sqlalchemy.orm import Session

_REPO_ROOT = Path(__file__).resolve().parents[3]
if (_REPO_ROOT / "GCS").is_dir() and str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def collect_telemetry_context(db: Session) -> Dict[str, Any]:
    try:
        from GCS.backend.mavlink_client import mavlink_manager
        from GCS.backend.mission_manager import serialize_mission
        from GCS.backend.models import GCSFlightLog, GCSMission

        telem = mavlink_manager.get_telemetry()
        latest_mission = db.query(GCSMission).order_by(GCSMission.id.desc()).first()
        recent_flights = db.query(GCSFlightLog).order_by(GCSFlightLog.started_at.desc()).limit(5).all()

        ts_iso = dt.datetime.fromtimestamp(float(telem.get("timestamp", 0.0)), tz=dt.timezone.utc).isoformat() if telem.get("timestamp") else None
        return {
            "available": True,
            "mode": telem.get("mode", "UNKNOWN"),
            "simulated": bool(telem.get("simulated", True)),
            "connected": bool(telem.get("connected", False)),
            "telemetry_status": telem.get("telemetry_status"),
            "uri": telem.get("uri"),
            "heartbeat_age_s": telem.get("heartbeat_age_s"),
            "armed": telem.get("armed"),
            "flight_mode": telem.get("flight_mode"),
            "flight_status": telem.get("flight_status"),
            "flight_duration_s": telem.get("flight_duration_s"),
            "gps": telem.get("gps"),
            "home": telem.get("home"),
            "distance_from_home_m": telem.get("distance_from_home_m"),
            "altitude_m": telem.get("altitude_m"),
            "relative_alt_m": telem.get("relative_alt_m"),
            "ground_speed_mps": telem.get("ground_speed_mps"),
            "vertical_speed_mps": telem.get("vertical_speed_mps"),
            "heading_deg": telem.get("heading_deg"),
            "attitude": telem.get("attitude"),
            "mission_progress": telem.get("mission"),
            "latest_mission": serialize_mission(latest_mission) if latest_mission else None,
            "recent_flights": [
                {
                    "flight_uid": f.flight_uid,
                    "mode": f.mode,
                    "started_at": f.started_at.isoformat() if f.started_at else None,
                    "duration_s": f.duration_s,
                    "wildlife_detections": f.wildlife_detections,
                }
                for f in recent_flights
            ],
            "timestamp": ts_iso,
        }
    except Exception as exc:
        return {
            "available": False,
            "connected": False,
            "mode": "UNAVAILABLE",
            "error": str(exc),
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
