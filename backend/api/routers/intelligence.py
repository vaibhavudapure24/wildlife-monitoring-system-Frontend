"""
Behavior, Anomaly, History, Animals, Alerts & Notification Testing Router.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from api.dependencies import Principal, require_viewer
from database import crud
from database.database import get_db
from database.models import (
    Alert,
    Animal,
    AnomalyEvent,
    BatteryTelemetry,
    BehaviorRecord,
    Detection,
    HealthRecord,
    Job,
    MediaAsset,
    Report,
    TrackingEvent,
)
from services.alert_service import alert_service
from services.camera_pipeline import pipeline_manager

router = APIRouter(tags=["Intelligence, History & Alerts"])


# ---------------------------------------------------------------------------
# Behavior & Anomaly
# ---------------------------------------------------------------------------

@router.get("/behavior", summary="Query recent behavior classifications or evaluate kinematics")
def get_behavior(
    tracking_id: Optional[int] = Query(None),
    speed_mps: Optional[float] = Query(None, ge=0.0),
    bbox: Optional[str] = Query(None, description="Comma-separated x1,y1,x2,y2"),
    limit: int = Query(50, ge=1, le=500),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    clf = pipeline_manager.ensure_behavior_classifier()
    model_method = "model" if clf.is_trained else "rule_based"

    if speed_mps is not None:
        parsed_bbox = (0.0, 0.0, 100.0, 100.0)
        if bbox:
            try:
                parts = [float(x.strip()) for x in bbox.split(",")[:4]]
                if len(parts) == 4:
                    parsed_bbox = tuple(parts)  # type: ignore[assignment]
            except ValueError:
                pass
        tid = tracking_id if tracking_id is not None else 1
        res = clf.update_and_classify(
            tracking_id=tid,
            curr_pos=((parsed_bbox[0] + parsed_bbox[2]) / 2.0, (parsed_bbox[1] + parsed_bbox[3]) / 2.0),
            prev_pos=None,
            prev_prev_pos=None,
            bbox=parsed_bbox,
            speed_mps=speed_mps,
        )
        res["method"] = "model" if res.get("is_ai_model") else "rule_based"
        return res

    rows = crud.list_behaviors(db, limit=limit)
    items = [
        {
            "id": r.id,
            "animal_id": r.animal_id,
            "behavior": r.behavior,
            "confidence": r.confidence,
            "duration_seconds": r.duration_seconds,
            "camera_id": r.camera_id,
            "timestamp": r.timestamp.isoformat(),
            "method": model_method,
        }
        for r in rows
    ]
    return {"method": model_method, "count": len(items), "records": items}


@router.post("/behavior", summary="Classify animal behavior using LSTM/Transformer or kinematic rules")
def classify_behavior(
    req: Dict[str, Any] = Body(...),
    _principal: Principal = Depends(require_viewer),
):
    clf = pipeline_manager.ensure_behavior_classifier()
    bbox_list = req.get("bbox") or [0.0, 0.0, 100.0, 100.0]
    bbox = tuple(float(x) for x in bbox_list[:4])
    curr_pos = tuple(float(x) for x in (req.get("curr_pos") or [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0])[:2])
    prev_pos = tuple(float(x) for x in req["prev_pos"][:2]) if req.get("prev_pos") else None
    prev_prev_pos = tuple(float(x) for x in req["prev_prev_pos"][:2]) if req.get("prev_prev_pos") else None

    res = clf.update_and_classify(
        tracking_id=int(req.get("tracking_id", 1)),
        curr_pos=curr_pos,  # type: ignore[arg-type]
        prev_pos=prev_pos,  # type: ignore[arg-type]
        prev_prev_pos=prev_prev_pos,  # type: ignore[arg-type]
        bbox=bbox,          # type: ignore[arg-type]
        speed_mps=float(req.get("speed_mps", 0.0)),
    )
    res["method"] = "model" if res.get("is_ai_model") else "rule_based"
    return res


@router.get("/anomaly", summary="Evaluate anomaly score / list recent anomaly events")
def get_anomaly(
    tracking_id: Optional[int] = Query(None),
    speed: Optional[float] = Query(None, ge=0.0),
    inactivity_seconds: float = Query(0.0, ge=0.0),
    running_seconds: float = Query(0.0, ge=0.0),
    distance_to_fence_m: float = Query(100.0),
    behavior_type: str = Query("walking"),
    limit: int = Query(50, ge=1, le=500),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    anom_det = pipeline_manager.ensure_anomaly_detector()
    stat_method = "model" if anom_det.iforest.is_fitted else "rule_based"

    if speed is not None or inactivity_seconds > 0 or running_seconds > 0 or distance_to_fence_m <= 0:
        spd_hist = [speed if speed is not None else 0.0] * 5
        eval_res = anom_det.evaluate(
            tracking_id=tracking_id or 1,
            speed_history=spd_hist,
            aspect_ratios=[1.2] * 5,
            distance_to_fence_m=distance_to_fence_m,
            inactivity_seconds=inactivity_seconds,
            running_seconds=running_seconds,
            behavior_type=behavior_type,
        )
        if eval_res is not None:
            is_rule = eval_res["anomaly_type"] in (
                "FENCE_ESCAPE", "ANIMAL_FALL", "PROLONGED_INACTIVITY", "CONTINUOUS_RUNNING", "AGGRESSION", "MEDICAL_EMERGENCY"
            )
            return {
                **eval_res,
                "severity": eval_res["severity"].value if hasattr(eval_res["severity"], "value") else str(eval_res["severity"]),
                "is_anomaly": True,
                "method": "rule_based" if is_rule else stat_method,
            }
        return {
            "is_anomaly": False,
            "anomaly_score": 0.0,
            "method": stat_method,
        }

    rows = crud.list_anomalies(db, limit=limit)
    items = [
        {
            "id": r.id,
            "animal_id": r.animal_id,
            "anomaly_type": r.anomaly_type,
            "anomaly_score": r.anomaly_score,
            "severity": r.severity,
            "confidence": r.confidence,
            "camera_id": r.camera_id,
            "details": r.details,
            "timestamp": r.timestamp.isoformat(),
            "method": stat_method if r.anomaly_type == "ABNORMAL_BEHAVIOR" else "rule_based",
        }
        for r in rows
    ]
    return {"method": stat_method, "count": len(items), "records": items}


@router.post("/anomaly", summary="Run anomaly detector on track feature sequence")
def detect_anomaly_post(
    req: Dict[str, Any] = Body(...),
    _principal: Principal = Depends(require_viewer),
):
    anom_det = pipeline_manager.ensure_anomaly_detector()
    stat_method = "model" if anom_det.iforest.is_fitted else "rule_based"
    res = anom_det.evaluate(
        tracking_id=int(req.get("tracking_id", 1)),
        speed_history=req.get("speed_history") or [0.5, 0.6, 0.7],
        aspect_ratios=req.get("aspect_ratios") or [1.2, 1.2, 1.2],
        distance_to_fence_m=float(req.get("distance_to_fence_m", 100.0)),
        nearest_neighbor_distance_m=float(req.get("nearest_neighbor_distance_m", 10.0)),
        inactivity_seconds=float(req.get("inactivity_seconds", 0.0)),
        running_seconds=float(req.get("running_seconds", 0.0)),
        behavior_type=str(req.get("behavior_type", "walking")),
    )
    if res is None:
        return {"status": "normal", "is_anomaly": False, "anomaly_score": 0.0, "method": stat_method}
    is_rule = res["anomaly_type"] in (
        "FENCE_ESCAPE", "ANIMAL_FALL", "PROLONGED_INACTIVITY", "CONTINUOUS_RUNNING", "AGGRESSION", "MEDICAL_EMERGENCY"
    )
    return {
        **res,
        "status": "anomaly",
        "severity": res["severity"].value if hasattr(res["severity"], "value") else str(res["severity"]),
        "is_anomaly": True,
        "method": "rule_based" if is_rule else stat_method,
    }


# ---------------------------------------------------------------------------
# Paginated History & Animals
# ---------------------------------------------------------------------------

def _parse_dt(val: Optional[str]) -> Optional[dt.datetime]:
    if not val:
        return None
    try:
        parsed = dt.datetime.fromisoformat(val.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed
    except Exception:
        return None


@router.get("/history", summary="Filtered & paginated detections, behavior, health, anomalies, alerts, battery & job history")
def get_history(
    category: str = Query("detections", pattern="^(detections|behavior|health|anomalies|alerts|battery|jobs|all)$"),
    species: Optional[str] = Query(None),
    camera_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    start_dt = _parse_dt(start_date)
    end_dt = _parse_dt(end_date)
    offset = (page - 1) * page_size

    if category == "behavior":
        q = db.query(BehaviorRecord)
        if camera_id:
            q = q.filter(BehaviorRecord.camera_id == camera_id)
        if start_dt:
            q = q.filter(BehaviorRecord.timestamp >= start_dt)
        if end_dt:
            q = q.filter(BehaviorRecord.timestamp <= end_dt)
        total = q.count()
        rows = q.order_by(BehaviorRecord.timestamp.desc()).offset(offset).limit(page_size).all()
        items = [
            {
                "category": "behavior",
                "id": r.id,
                "animal_id": r.animal_id,
                "behavior": r.behavior,
                "confidence": r.confidence,
                "duration_seconds": r.duration_seconds,
                "camera_id": r.camera_id,
                "timestamp": r.timestamp.isoformat(),
            }
            for r in rows
        ]
    elif category == "health":
        q = db.query(HealthRecord)
        if start_dt:
            q = q.filter(HealthRecord.timestamp >= start_dt)
        if end_dt:
            q = q.filter(HealthRecord.timestamp <= end_dt)
        total = q.count()
        rows = q.order_by(HealthRecord.timestamp.desc()).offset(offset).limit(page_size).all()
        items = [
            {
                "category": "health",
                "id": r.id,
                "animal_id": r.animal_id,
                "activity_level": r.activity_level,
                "stress_index": r.stress_index,
                "injury_risk_score": r.injury_risk_score,
                "daily_movement_m": r.daily_movement_m,
                "diagnostics": r.diagnostics,
                "timestamp": r.timestamp.isoformat(),
            }
            for r in rows
        ]
    elif category == "anomalies":
        q = db.query(AnomalyEvent)
        if camera_id:
            q = q.filter(AnomalyEvent.camera_id == camera_id)
        if start_dt:
            q = q.filter(AnomalyEvent.timestamp >= start_dt)
        if end_dt:
            q = q.filter(AnomalyEvent.timestamp <= end_dt)
        total = q.count()
        rows = q.order_by(AnomalyEvent.timestamp.desc()).offset(offset).limit(page_size).all()
        items = [
            {
                "category": "anomaly",
                "id": r.id,
                "animal_id": r.animal_id,
                "anomaly_type": r.anomaly_type,
                "anomaly_score": r.anomaly_score,
                "severity": r.severity,
                "confidence": r.confidence,
                "camera_id": r.camera_id,
                "details": r.details,
                "timestamp": r.timestamp.isoformat(),
            }
            for r in rows
        ]
    elif category == "alerts":
        q = db.query(Alert)
        if camera_id:
            q = q.filter(Alert.camera_id == camera_id)
        if start_dt:
            q = q.filter(Alert.timestamp >= start_dt)
        if end_dt:
            q = q.filter(Alert.timestamp <= end_dt)
        total = q.count()
        rows = q.order_by(Alert.timestamp.desc()).offset(offset).limit(page_size).all()
        items = [
            {
                "category": "alert",
                "id": a.id,
                "animal_id": a.animal_id,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "message": a.message,
                "camera_id": a.camera_id,
                "zone_name": a.zone_name,
                "acknowledged": a.acknowledged,
                "snapshot_path": a.snapshot_path,
                "timestamp": a.timestamp.isoformat(),
            }
            for a in rows
        ]
    elif category == "battery":
        q = db.query(BatteryTelemetry)
        if start_dt:
            q = q.filter(BatteryTelemetry.ts >= start_dt)
        if end_dt:
            q = q.filter(BatteryTelemetry.ts <= end_dt)
        total = q.count()
        rows = q.order_by(BatteryTelemetry.ts.desc()).offset(offset).limit(page_size).all()
        items = [
            {
                "category": "battery",
                "id": b.id,
                "device_id": b.device_id,
                "pack_v": b.pack_v,
                "cells_v": [b.cell_1_v, b.cell_2_v, b.cell_3_v, b.cell_4_v],
                "current_a": b.current_a,
                "power_w": b.power_w,
                "max_temp_c": b.max_temp_c,
                "soc": b.soc,
                "soh": b.soh,
                "simulated": b.simulated,
                "timestamp": b.ts.isoformat(),
            }
            for b in rows
        ]
    elif category == "jobs":
        q = db.query(Job)
        total = q.count()
        rows = q.order_by(Job.created_at.desc()).offset(offset).limit(page_size).all()
        items = [
            {
                "category": "job",
                "id": j.id,
                "job_type": j.job_type,
                "status": j.status,
                "filename": j.filename,
                "file_path": j.file_path,
                "progress_pct": j.progress_pct,
                "result": json.loads(j.result_json) if j.result_json else None,
                "error_message": j.error_message,
                "timestamp": j.created_at.isoformat(),
            }
            for j in rows
        ]
    else:
        q = db.query(Detection)
        if species:
            q = q.filter(Detection.species == species)
        if camera_id:
            q = q.filter(Detection.camera_id == camera_id)
        if start_dt:
            q = q.filter(Detection.timestamp >= start_dt)
        if end_dt:
            q = q.filter(Detection.timestamp <= end_dt)
        total = q.count()
        rows = q.order_by(Detection.timestamp.desc()).offset(offset).limit(page_size).all()
        items = [
            {
                "category": "detection",
                "id": d.id,
                "animal_id": d.animal_id,
                "species": d.species,
                "confidence": d.confidence,
                "camera_id": d.camera_id,
                "bbox": [d.bbox_x1, d.bbox_y1, d.bbox_x2, d.bbox_y2],
                "gps_lat": d.gps_lat,
                "gps_lon": d.gps_lon,
                "image_path": d.image_path,
                "timestamp": d.timestamp.isoformat(),
            }
            for d in rows
        ]

    total_pages = max(1, (total + page_size - 1) // page_size)
    return {
        "category": category,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
        "items": items,
        "detections": items,
        "history": items,
        "count": len(items),
    }


@router.get("/animals", summary="List tracked animals with latest telemetry")
def list_animals(
    species: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    limit: Optional[int] = Query(None, ge=1, le=500),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    eff_size = limit if limit is not None else page_size
    q = db.query(Animal)
    if species:
        q = q.filter(Animal.species == species)
    total = q.count()
    animals = q.order_by(Animal.last_seen.desc()).offset((page - 1) * eff_size).limit(eff_size).all()

    out = []
    for a in animals:
        beh = db.query(BehaviorRecord).filter(BehaviorRecord.animal_id == a.id).order_by(BehaviorRecord.timestamp.desc()).first()
        hlth = db.query(HealthRecord).filter(HealthRecord.animal_id == a.id).order_by(HealthRecord.timestamp.desc()).first()
        trk = db.query(TrackingEvent).filter(TrackingEvent.animal_id == a.id).order_by(TrackingEvent.timestamp.desc()).first()
        det_count = db.query(func.count(Detection.id)).filter(Detection.animal_id == a.id).scalar() or 0
        health_dict = (
            {
                "activity_level": hlth.activity_level,
                "stress_index": hlth.stress_index,
                "injury_risk_score": hlth.injury_risk_score,
            }
            if hlth
            else None
        )
        out.append(
            {
                "id": a.id,
                "track_uid": a.track_uid,
                "tracking_id": trk.tracking_id if trk else a.id,
                "species": a.species,
                "rfid_tag": a.rfid_tag,
                "estimated_age": a.estimated_age,
                "estimated_sex": a.estimated_sex,
                "active": a.active,
                "detection_count": det_count,
                "name": f"{a.species.title()} ({a.track_uid})",
                "first_seen": a.first_seen.isoformat() if a.first_seen else None,
                "last_seen": a.last_seen.isoformat() if a.last_seen else None,
                "latest_behavior": beh.behavior if beh else None,
                "latest_speed_mps": round(float(trk.speed_mps), 2) if trk else 0.0,
                "health": health_dict,
                "latest_health": health_dict,
            }
        )
    return {"total": total, "count": len(out), "page": page, "page_size": eff_size, "animals": out}


@router.get("/animals/{animal_id}", summary="Get detailed profile & trail for a single animal")
def get_animal_detail(
    animal_id: int,
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    animal = (
        db.query(Animal)
        .filter((Animal.id == animal_id) | (Animal.track_uid == f"trk_{animal_id}"))
        .first()
    )
    if animal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Animal '{animal_id}' not found.")

    detections = db.query(Detection).filter(Detection.animal_id == animal.id).order_by(Detection.timestamp.desc()).limit(100).all()
    behaviors = db.query(BehaviorRecord).filter(BehaviorRecord.animal_id == animal.id).order_by(BehaviorRecord.timestamp.desc()).limit(50).all()
    health_recs = db.query(HealthRecord).filter(HealthRecord.animal_id == animal.id).order_by(HealthRecord.timestamp.desc()).limit(10).all()
    tracks = db.query(TrackingEvent).filter(TrackingEvent.animal_id == animal.id).order_by(TrackingEvent.timestamp.desc()).limit(100).all()
    alerts = db.query(Alert).filter(Alert.animal_id == animal.id).order_by(Alert.timestamp.desc()).limit(20).all()
    snapshots = db.query(MediaAsset).filter(MediaAsset.animal_id == animal.id).order_by(MediaAsset.timestamp.desc()).limit(20).all()
    latest_health = health_recs[0] if health_recs else None

    animal_obj = {
        "id": animal.id,
        "track_uid": animal.track_uid,
        "tracking_id": tracks[0].tracking_id if tracks else animal.id,
        "species": animal.species,
        "rfid_tag": animal.rfid_tag,
        "estimated_age": animal.estimated_age,
        "estimated_sex": animal.estimated_sex,
        "notes": animal.notes,
        "active": animal.active,
        "name": f"{animal.species.title()} ({animal.track_uid})",
        "first_seen": animal.first_seen.isoformat() if animal.first_seen else None,
        "last_seen": animal.last_seen.isoformat() if animal.last_seen else None,
    }

    return {
        **animal_obj,
        "animal": animal_obj,
        "detections": [
            {
                "id": d.id,
                "species": d.species,
                "confidence": round(d.confidence, 4),
                "camera_id": d.camera_id,
                "bbox": [d.bbox_x1, d.bbox_y1, d.bbox_x2, d.bbox_y2],
                "image_path": d.image_path,
                "timestamp": d.timestamp.isoformat(),
            }
            for d in detections
        ],
        "behaviors": [
            {"id": b.id, "behavior": b.behavior, "confidence": b.confidence, "timestamp": b.timestamp.isoformat()}
            for b in behaviors
        ],
        "health": {
            "activity_level": latest_health.activity_level,
            "stress_index": latest_health.stress_index,
            "injury_risk_score": latest_health.injury_risk_score,
            "diagnostics": latest_health.diagnostics,
        } if latest_health else None,
        "health_records": [
            {
                "activity_level": h.activity_level,
                "stress_index": h.stress_index,
                "injury_risk_score": h.injury_risk_score,
                "timestamp": h.timestamp.isoformat(),
            }
            for h in health_recs
        ],
        "snapshots": [
            {
                "id": s.id,
                "file_path": s.file_path,
                "caption": getattr(s, "caption", None) or "Animal Snapshot",
                "timestamp": s.timestamp.isoformat(),
            }
            for s in snapshots
        ],
        "trail": [
            {"x": t.pos_x, "y": t.pos_y, "speed_mps": t.speed_mps, "timestamp": t.timestamp.isoformat()}
            for t in reversed(tracks)
        ],
        "alerts": [
            {
                "id": al.id,
                "alert_type": al.alert_type,
                "severity": al.severity,
                "message": al.message,
                "acknowledged": al.acknowledged,
                "timestamp": al.timestamp.isoformat(),
            }
            for al in alerts
        ],
    }


@router.get("/evidence", summary="Unified forensic evidence vault across detections, alerts, snapshots, and video uploads")
def get_evidence_vault(
    evidence_type: str = Query("all", pattern="^(all|detection|alert|snapshot|video)$"),
    species: Optional[str] = Query(None),
    camera_id: Optional[str] = Query(None),
    limit: int = Query(150, ge=1, le=500),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    items: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()

    def _to_asset_url(path_str: Optional[str]) -> Optional[str]:
        if not path_str:
            return None
        clean = path_str.lstrip("/")
        if clean.startswith(("outputs/", "datasets/")):
            return f"/{clean}"
        return f"/{clean}" if os.path.exists(clean) else None

    # 1. Detection evidence with saved annotated frames
    if evidence_type in ("all", "detection"):
        dq = db.query(Detection).filter(Detection.image_path.isnot(None))
        if species:
            dq = dq.filter(Detection.species == species)
        if camera_id:
            dq = dq.filter(Detection.camera_id == camera_id)
        for d in dq.order_by(Detection.timestamp.desc()).limit(limit).all():
            if not d.image_path:
                continue
            url = _to_asset_url(d.image_path)
            if not url or not os.path.exists(d.image_path.lstrip("/")):
                continue
            seen_paths.add(d.image_path.lstrip("/"))
            items.append(
                {
                    "evidence_id": f"DET-{d.id}",
                    "source_type": "detection",
                    "media_type": "image",
                    "title": f"{d.species.title()} Detection ({d.confidence * 100:.1f}%)",
                    "species": d.species,
                    "confidence": round(float(d.confidence), 4),
                    "severity": None,
                    "camera_id": d.camera_id or "api_upload",
                    "bbox": [d.bbox_x1, d.bbox_y1, d.bbox_x2, d.bbox_y2],
                    "gps_lat": d.gps_lat,
                    "gps_lon": d.gps_lon,
                    "url": url,
                    "filename": os.path.basename(d.image_path),
                    "record_id": d.id,
                    "timestamp": d.timestamp.isoformat(),
                }
            )

    # 2. Alert incident evidence (with snapshot/video or critical/high incident metadata)
    if evidence_type in ("all", "alert"):
        aq = db.query(Alert)
        if camera_id:
            aq = aq.filter(Alert.camera_id == camera_id)
        for a in aq.order_by(Alert.timestamp.desc()).limit(limit).all():
            asset_path = a.snapshot_path or a.video_path
            asset_url = _to_asset_url(asset_path) if asset_path and os.path.exists(asset_path.lstrip("/")) else None
            if asset_path and asset_url:
                seen_paths.add(asset_path.lstrip("/"))
            if asset_url or a.severity in ("critical", "high", "warning"):
                items.append(
                    {
                        "evidence_id": f"ALT-{a.id}",
                        "source_type": "alert",
                        "media_type": "video" if a.video_path else ("image" if asset_url else "log"),
                        "title": f"{a.alert_type.replace('_', ' ').title()}",
                        "species": None,
                        "confidence": None,
                        "severity": a.severity,
                        "message": a.message,
                        "camera_id": a.camera_id or a.zone_name or "system",
                        "zone_name": a.zone_name,
                        "gps_lat": a.gps_lat,
                        "gps_lon": a.gps_lon,
                        "acknowledged": a.acknowledged,
                        "url": asset_url,
                        "filename": os.path.basename(asset_path) if asset_path else f"alert_{a.id}.json",
                        "record_id": a.id,
                        "timestamp": a.timestamp.isoformat(),
                    }
                )

    # 3. MediaAsset DB entries
    for m in db.query(MediaAsset).order_by(MediaAsset.timestamp.desc()).limit(limit).all():
        rel = (m.file_path or "").lstrip("/")
        if not rel or rel in seen_paths or not os.path.exists(rel):
            continue
        mtype = m.media_type.value if hasattr(m.media_type, "value") else str(m.media_type)
        ev_cat = "video" if mtype == "video" else "snapshot"
        if evidence_type not in ("all", ev_cat):
            continue
        seen_paths.add(rel)
        items.append(
            {
                "evidence_id": f"MED-{m.id}",
                "source_type": ev_cat,
                "media_type": mtype,
                "title": f"Captured {mtype.title()}",
                "species": None,
                "confidence": None,
                "severity": None,
                "camera_id": m.camera_id or "live_cam",
                "url": f"/{rel}",
                "filename": os.path.basename(rel),
                "record_id": m.id,
                "timestamp": m.timestamp.isoformat(),
            }
        )

    # 4. On-disk evidence artifacts (annotated outputs, snapshots, uploaded videos)
    disk_dirs = [
        ("outputs/detections", "detection", "image"),
        ("outputs/annotated", "detection", "image"),
        ("outputs/snapshots", "snapshot", "image"),
        ("outputs/uploads", "video", "video"),
    ]
    for folder, src_type, mtype in disk_dirs:
        if not os.path.isdir(folder):
            continue
        for fname in sorted(os.listdir(folder), reverse=True):
            lower = fname.lower()
            is_vid = lower.endswith((".mp4", ".avi", ".mov", ".mkv"))
            is_img = lower.endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp"))
            if not (is_vid or is_img):
                continue
            rel = f"{folder}/{fname}"
            if rel in seen_paths:
                continue
            eff_src = "video" if is_vid else src_type
            eff_media = "video" if is_vid else mtype
            if evidence_type not in ("all", eff_src):
                continue
            seen_paths.add(rel)
            mtime = dt.datetime.fromtimestamp(os.path.getmtime(rel), tz=dt.timezone.utc).isoformat()
            items.append(
                {
                    "evidence_id": f"FS-{len(items)+1}",
                    "source_type": eff_src,
                    "media_type": eff_media,
                    "title": fname,
                    "species": None,
                    "confidence": None,
                    "severity": None,
                    "camera_id": folder.split("/")[-1],
                    "url": f"/{rel}",
                    "filename": fname,
                    "timestamp": mtime,
                }
            )

    items.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    items = items[:limit]
    summary = {
        "total": len(items),
        "detections": sum(1 for x in items if x["source_type"] == "detection"),
        "alerts": sum(1 for x in items if x["source_type"] == "alert"),
        "snapshots": sum(1 for x in items if x["source_type"] == "snapshot"),
        "videos": sum(1 for x in items if x["source_type"] == "video"),
    }
    return {"count": len(items), "summary": summary, "evidence": items}


@router.get("/records", summary="Unified database table summary & recent records across all tables")
def get_all_records_overview(
    limit: int = Query(100, ge=1, le=500),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    counts = {
        "animals": db.query(func.count(Animal.id)).scalar() or 0,
        "detections": db.query(func.count(Detection.id)).scalar() or 0,
        "tracking_events": db.query(func.count(TrackingEvent.id)).scalar() or 0,
        "behaviors": db.query(func.count(BehaviorRecord.id)).scalar() or 0,
        "health_records": db.query(func.count(HealthRecord.id)).scalar() or 0,
        "anomalies": db.query(func.count(AnomalyEvent.id)).scalar() or 0,
        "alerts": db.query(func.count(Alert.id)).scalar() or 0,
        "battery_telemetry": db.query(func.count(BatteryTelemetry.id)).scalar() or 0,
        "jobs": db.query(func.count(Job.id)).scalar() or 0,
        "reports": db.query(func.count(Report.id)).scalar() or 0,
    }
    jobs = [
        {
            "id": j.id,
            "job_type": j.job_type,
            "status": j.status,
            "filename": j.filename,
            "progress_pct": j.progress_pct,
            "result": json.loads(j.result_json) if j.result_json else None,
            "error_message": j.error_message,
            "created_at": j.created_at.isoformat(),
        }
        for j in db.query(Job).order_by(Job.created_at.desc()).limit(limit).all()
    ]
    return {"counts": counts, "jobs": jobs}


# ---------------------------------------------------------------------------
# Alerts & Notification Tests
# ---------------------------------------------------------------------------

@router.get("/alerts", summary="List system & wildlife alerts")
def get_alerts(
    acknowledged: Optional[bool] = Query(None),
    unacknowledged_only: bool = Query(False),
    severity: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    q = db.query(Alert)
    if unacknowledged_only:
        q = q.filter(Alert.acknowledged == False)
    elif acknowledged is not None:
        q = q.filter(Alert.acknowledged == acknowledged)
    if severity:
        q = q.filter(Alert.severity == severity.lower())
    rows = q.order_by(Alert.timestamp.desc()).limit(limit).all()
    items = [
        {
            "id": a.id,
            "animal_id": a.animal_id,
            "alert_type": a.alert_type,
            "severity": a.severity,
            "message": a.message,
            "camera_id": a.camera_id,
            "zone_name": a.zone_name,
            "gps_lat": a.gps_lat,
            "gps_lon": a.gps_lon,
            "acknowledged": a.acknowledged,
            "notified_email": a.notified_email,
            "notified_telegram": a.notified_telegram,
            "notified_sms": a.notified_sms,
            "timestamp": a.timestamp.isoformat(),
        }
        for a in rows
    ]
    return {"alerts": items, "count": len(items)}


@router.post("/alerts/{alert_id}/ack", summary="Acknowledge an alert")
@router.post("/alerts/{alert_id}/acknowledge", include_in_schema=False)
def ack_alert(
    alert_id: int,
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    updated = crud.acknowledge_alert(db, alert_id)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Alert {alert_id} not found.")
    return {"id": updated.id, "acknowledged": updated.acknowledged, "status": "acknowledged"}


@router.post("/notifications/test/{channel}", summary="Send test notification via email, telegram, or sms")
@router.post("/alerts/test/{channel}", include_in_schema=False)
def test_notification_channel(
    channel: str,
    target: Optional[str] = Query(None, description="Override recipient email or phone number"),
    _principal: Principal = Depends(require_viewer),
):
    try:
        return alert_service.test_channel(channel, target=target)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
