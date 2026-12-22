"""
Wildlife Detection & Tracking Context Provider for DroneAI Assistant.
Queries actual Detection, Animal, and Alert records from the database (never fabricates).
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any, Dict

from sqlalchemy.orm import Session

from database.models import Alert, Animal, Detection

_REPO_ROOT = Path(__file__).resolve().parents[3]
if (_REPO_ROOT / "GCS").is_dir() and str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def collect_wildlife_context(db: Session) -> Dict[str, Any]:
    from GCS.backend.wildlife_bridge import is_wildlife_species

    now = dt.datetime.now(dt.timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    all_rows = db.query(Detection).order_by(Detection.timestamp.desc()).limit(5000).all()
    wildlife_rows = [r for r in all_rows if is_wildlife_species(r.species)]

    today_count = 0
    species_counts: Dict[str, int] = {}
    camera_counts: Dict[str, int] = {}

    for r in wildlife_rows:
        sp = r.species.lower()
        species_counts[sp] = species_counts.get(sp, 0) + 1
        cam = r.camera_id or "unknown"
        camera_counts[cam] = camera_counts.get(cam, 0) + 1
        if r.timestamp:
            ts = r.timestamp if r.timestamp.tzinfo else r.timestamp.replace(tzinfo=dt.timezone.utc)
            if ts >= today_start:
                today_count += 1

    latest = wildlife_rows[0] if wildlife_rows else None
    top_area = max(camera_counts.items(), key=lambda x: x[1]) if camera_counts else None
    total_animals = db.query(Animal).count()
    unack_alerts = db.query(Alert).filter(Alert.acknowledged == False).count()
    recent_animals = db.query(Animal).order_by(Animal.last_seen.desc()).limit(5).all()
    recent_alerts = db.query(Alert).filter(Alert.acknowledged == False).order_by(Alert.timestamp.desc()).limit(5).all()

    def _serialize_det(det: Detection) -> Dict[str, Any]:
        ts = det.timestamp
        ts_iso = (ts if ts.tzinfo else ts.replace(tzinfo=dt.timezone.utc)).isoformat() if ts else None
        return {
            "id": det.id,
            "species": det.species,
            "confidence": round(float(det.confidence), 4),
            "camera_id": det.camera_id,
            "gps_lat": det.gps_lat,
            "gps_lon": det.gps_lon,
            "gps_alt": det.gps_alt,
            "timestamp": ts_iso,
            "simulated": bool(det.camera_id and "sim" in det.camera_id.lower()),
        }

    return {
        "total_wildlife_detections": len(wildlife_rows),
        "today_wildlife_detections": today_count,
        "tracked_unique_animals": total_animals,
        "unacknowledged_alerts": unack_alerts,
        "species_counts": dict(sorted(species_counts.items(), key=lambda x: -x[1])),
        "camera_activity": dict(sorted(camera_counts.items(), key=lambda x: -x[1])),
        "highest_activity_area": {"camera_or_zone": top_area[0], "count": top_area[1]} if top_area else None,
        "latest_detection": _serialize_det(latest) if latest else None,
        "recent_detections": [_serialize_det(d) for d in wildlife_rows[:5]],
        "recent_tracks": [
            {
                "track_uid": a.track_uid,
                "species": a.species,
                "active": bool(a.active),
                "last_seen": (a.last_seen if a.last_seen.tzinfo else a.last_seen.replace(tzinfo=dt.timezone.utc)).isoformat()
                if a.last_seen
                else None,
            }
            for a in recent_animals
        ],
        "recent_alerts": [
            {
                "id": al.id,
                "type": al.alert_type,
                "severity": al.severity,
                "message": al.message,
                "timestamp": (al.timestamp if al.timestamp.tzinfo else al.timestamp.replace(tzinfo=dt.timezone.utc)).isoformat()
                if al.timestamp
                else None,
            }
            for al in recent_alerts
        ],
        "timestamp": now.isoformat(),
    }
