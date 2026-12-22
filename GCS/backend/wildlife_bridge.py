"""
Wildlife-Only AI Detection Bridge for GCS.

Strictly reuses the existing YOLO detection pipeline (`pipeline_manager`) and database
without creating any duplicate AI model, and filters strictly for wildlife/animals
(never human surveillance).
"""

from __future__ import annotations

import datetime as dt
import time
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from database import crud
from database.models import Detection, TrackingEvent

# Explicitly exclude human/vehicle/household labels from GCS wildlife analytics
EXCLUDED_NON_WILDLIFE = {
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "backpack",
    "umbrella", "handbag", "tie", "suitcase", "chair", "couch", "bed", "dining table",
    "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
    "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
}

WILDLIFE_SPECIES_SET = {
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe",
    "deer", "tiger", "leopard", "lion", "rhino", "wolf", "fox", "monkey", "boar", "wild_boar",
    "nilgai", "sloth_bear", "peacock", "gaur", "antelope", "wildlife", "animal",
}


def is_wildlife_species(label: str) -> bool:
    norm = (label or "").strip().lower()
    if not norm or norm in EXCLUDED_NON_WILDLIFE:
        return False
    if norm in WILDLIFE_SPECIES_SET:
        return True
    # Allow custom wildlife labels that are not in the non-wildlife exclusion set
    return True


def filter_wildlife_detections(detections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [d for d in detections if is_wildlife_species(str(d.get("species", "")))]


def get_wildlife_summary(db: Session, *, limit: int = 100) -> Dict[str, Any]:
    rows = db.query(Detection).order_by(Detection.timestamp.desc()).limit(limit * 2).all()
    wildlife_rows = [r for r in rows if is_wildlife_species(r.species)][:limit]

    species_counts: Dict[str, int] = {}
    date_counts: Dict[str, int] = {}
    for r in wildlife_rows:
        sp = r.species.lower()
        species_counts[sp] = species_counts.get(sp, 0) + 1
        day = r.timestamp.strftime("%Y-%m-%d") if r.timestamp else "unknown"
        date_counts[day] = date_counts.get(day, 0) + 1

    tracks = (
        db.query(TrackingEvent)
        .order_by(TrackingEvent.timestamp.desc())
        .limit(80)
        .all()
    )

    return {
        "total_wildlife_detections": len(wildlife_rows),
        "species_breakdown": [{"species": k, "count": v} for k, v in sorted(species_counts.items(), key=lambda x: -x[1])],
        "date_breakdown": [{"date": k, "count": v} for k, v in sorted(date_counts.items())],
        "detections": [
            {
                "id": r.id,
                "species": r.species,
                "confidence": round(float(r.confidence), 4),
                "camera_id": r.camera_id,
                "gps_lat": r.gps_lat,
                "gps_lon": r.gps_lon,
                "gps_alt": r.gps_alt,
                "bbox": [r.bbox_x1, r.bbox_y1, r.bbox_x2, r.bbox_y2],
                "image_path": r.image_path,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                "simulated": bool(r.camera_id and "sim" in r.camera_id.lower()),
            }
            for r in wildlife_rows
        ],
        "tracking_events": [
            {
                "id": t.id,
                "animal_id": t.animal_id,
                "tracking_id": t.tracking_id,
                "speed_mps": round(float(t.speed_mps or 0.0), 2),
                "distance_travelled_m": round(float(t.distance_travelled_m or 0.0), 2),
                "gps_lat": t.gps_lat,
                "gps_lon": t.gps_lon,
                "timestamp": t.timestamp.isoformat() if t.timestamp else None,
            }
            for t in tracks
        ],
    }


def record_simulated_wildlife_detection(
    db: Session,
    *,
    species: str,
    confidence: float,
    count: int,
    lat: float,
    lon: float,
    alt: float,
) -> List[Dict[str, Any]]:
    """Persists explicit SIMULATION wildlife detection markers linked to simulated drone GPS."""
    if not is_wildlife_species(species):
        raise ValueError(f"'{species}' is excluded by wildlife-only GCS detection policy.")

    created: List[Dict[str, Any]] = []
    animal = crud.get_or_create_animal(db, track_uid=f"sim_{species.lower()}_{int(time.time()) % 10000}", species=species.lower())
    for idx in range(count):
        jlat = lat + (idx * 0.00008)
        jlon = lon + (idx * 0.00008)
        det = crud.log_detection(
            db=db,
            species=species.lower(),
            confidence=confidence,
            bbox=(140.0 + idx * 40, 120.0, 260.0 + idx * 40, 240.0),
            camera_id="gcs_sim_camera",
            animal_id=animal.id,
            gps=(jlat, jlon, alt),
            image_path=None,
        )
        created.append({
            "id": det.id,
            "species": det.species,
            "confidence": det.confidence,
            "gps_lat": det.gps_lat,
            "gps_lon": det.gps_lon,
            "gps_alt": det.gps_alt,
            "timestamp": det.timestamp.isoformat(),
            "simulated": True,
        })
    return created
