"""
Unified Dashboard REST API Router.
Reuses existing detection, video source, database CRUD, config, training, and BMS modules
without duplicating business logic.
"""

from __future__ import annotations

import base64
import datetime as dt
import glob
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import desc, func, text
from sqlalchemy.orm import Session

from database.crud import (
    acknowledge_alert,
    create_alert,
    get_animal_by_id,
    get_animal_trajectory,
    get_dashboard_counts,
    get_detection_history,
    get_latest_health,
    get_species_counts,
    list_alerts,
    list_animals,
    list_behaviors,
    list_cameras,
    log_detection,
    register_camera,
)
from database.database import get_db
from database.models import (
    Alert,
    AlertSeverity,
    AlertType,
    Animal,
    CameraType,
    Detection,
    MediaAsset,
    MediaType,
)
from integrations.bms import bms_manager
from utils.config_loader import load_config, resolve_path
from utils.logger import get_logger
from utils.security import sanitize_filename

logger = get_logger(__name__)

router = APIRouter(prefix="", tags=["Dashboard API"])

# Runtime mutable settings (loaded lazily from config.yaml)
_runtime_state: Dict[str, Any] = {
    "active_model_type": None,
    "active_model_path": None,
    "confidence_threshold": None,
    "iou_threshold": None,
    "notification_channels": {
        "email": {"enabled": False, "smtp_host": "smtp.gmail.com", "smtp_port": 587, "recipients": []},
        "telegram": {"enabled": False, "chat_id": "", "bot_token_configured": False},
        "sms": {"enabled": False, "recipients": [], "twilio_configured": False},
    },
    "alert_rules": {
        "cooldown_seconds": 300,
        "confidence_min": 0.45,
        "geofence_breach_severity": "critical",
        "battery_rth_pct": 22.0,
    },
    "training_process": None,
    "training_status": "idle",
    "training_last_log": None,
    "geofence_polygon": [
        [20.7824, 76.6760],
        [20.7824, 76.6800],
        [20.7785, 76.6800],
        [20.7785, 76.6760],
    ],
}


def _init_runtime_from_config() -> None:
    cfg = load_config()
    if _runtime_state["active_model_type"] is None:
        _runtime_state["active_model_type"] = str(getattr(cfg.detection, "model_type", "yolo11"))
    if _runtime_state["active_model_path"] is None:
        _runtime_state["active_model_path"] = str(getattr(cfg.detection, "model_path", "models/yolo11m.pt"))
    if _runtime_state["confidence_threshold"] is None:
        _runtime_state["confidence_threshold"] = float(getattr(cfg.detection, "confidence_threshold", 0.50))
    if _runtime_state["iou_threshold"] is None:
        _runtime_state["iou_threshold"] = float(getattr(cfg.detection, "iou_threshold", 0.40))


# ---------------------------------------------------------------------------
# 1. Command Center Overview
# ---------------------------------------------------------------------------

@router.get("/overview")
def get_command_center_overview(db: Session = Depends(get_db)):
    _init_runtime_from_config()
    counts = get_dashboard_counts(db)
    species_counts = get_species_counts(db)

    now = dt.datetime.now(dt.timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    detections_today = (
        db.query(func.count(Detection.id))
        .filter(Detection.timestamp >= today_start)
        .scalar()
        or 0
    )

    recent_dets = get_detection_history(db, limit=25)
    recent_alerts = list_alerts(db, unacknowledged_only=True, limit=10)
    bms = bms_manager.get_snapshot()

    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    return {
        "kpis": {
            "animals_today": detections_today,
            "total_animals_registered": counts["total_animals"],
            "species_count": len(species_counts),
            "total_detections": counts["total_detections"],
            "active_alerts": counts["active_alerts"],
            "critical_alerts": counts["critical_alerts"],
            "active_cameras": counts["total_cameras"],
            "system_health": "healthy" if db_ok else "degraded",
        },
        "species_counts": species_counts,
        "bms": bms,
        "recent_detections": [
            {
                "id": d.id,
                "species": d.species,
                "confidence": round(d.confidence, 4),
                "camera_id": d.camera_id,
                "gps_lat": d.gps_lat,
                "gps_lon": d.gps_lon,
                "timestamp": d.timestamp.isoformat(),
            }
            for d in recent_dets
        ],
        "recent_alerts": [
            {
                "id": a.id,
                "alert_type": a.alert_type.value if hasattr(a.alert_type, "value") else str(a.alert_type),
                "severity": a.severity.value if hasattr(a.severity, "value") else str(a.severity),
                "message": a.message,
                "camera_id": a.camera_id,
                "zone_name": a.zone_name,
                "acknowledged": a.acknowledged,
                "timestamp": a.timestamp.isoformat(),
            }
            for a in recent_alerts
        ],
    }


# ---------------------------------------------------------------------------
# 2. Alerts Creation & Notification Channels (Animals/Alerts listing served by intelligence router)
# ---------------------------------------------------------------------------

class AlertCreateBody(BaseModel):
    alert_type: str = "fence_escape"
    severity: str = "warning"
    message: str
    camera_id: Optional[str] = None
    zone_name: Optional[str] = None


@router.post("/alerts")
def create_manual_alert(body: AlertCreateBody, db: Session = Depends(get_db)):
    alert = create_alert(
        db=db,
        alert_type=body.alert_type,
        severity=body.severity,
        message=body.message,
        camera_id=body.camera_id,
        zone_name=body.zone_name,
    )
    return {"id": alert.id, "status": "created"}


@router.get("/alerts/channels")
def get_alert_channels():
    cfg = load_config()
    notif = cfg.get("notifications", {})
    return {
        "channels": {
            "email": {
                "enabled": bool(notif.get("email", {}).get("enabled", _runtime_state["notification_channels"]["email"]["enabled"])),
                "smtp_host": notif.get("email", {}).get("smtp_host", "smtp.gmail.com"),
                "smtp_port": notif.get("email", {}).get("smtp_port", 587),
                "recipients": notif.get("email", {}).get("recipients", []),
                "status": "planned",
            },
            "telegram": {
                "enabled": bool(notif.get("telegram", {}).get("enabled", False)),
                "chat_id": notif.get("telegram", {}).get("chat_id", ""),
                "status": "planned",
            },
            "sms": {
                "enabled": bool(notif.get("sms", {}).get("enabled", False)),
                "recipients": notif.get("sms", {}).get("recipients", []),
                "status": "planned",
            },
        },
        "rules": _runtime_state["alert_rules"],
    }


@router.put("/alerts/channels")
def update_alert_channels(payload: Dict[str, Any]):
    if "channels" in payload and isinstance(payload["channels"], dict):
        _runtime_state["notification_channels"].update(payload["channels"])
    if "rules" in payload and isinstance(payload["rules"], dict):
        _runtime_state["alert_rules"].update(payload["rules"])
    return {"status": "updated", "channels": _runtime_state["notification_channels"], "rules": _runtime_state["alert_rules"]}


# ---------------------------------------------------------------------------
# 4. Analytics (Real DB Queries)
# ---------------------------------------------------------------------------

@router.get("/analytics")
def get_analytics_data(
    start_a: Optional[str] = Query(None),
    end_a: Optional[str] = Query(None),
    start_b: Optional[str] = Query(None),
    end_b: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    dets = get_detection_history(db, limit=2000)

    species_dist: Dict[str, int] = {}
    hourly_heatmap = [{"hour": h, "count": 0} for h in range(24)]
    daily_series: Dict[str, int] = {}
    conf_bins = [
        {"range": "0.0-0.2", "count": 0},
        {"range": "0.2-0.4", "count": 0},
        {"range": "0.4-0.6", "count": 0},
        {"range": "0.6-0.8", "count": 0},
        {"range": "0.8-1.0", "count": 0},
    ]

    for d in dets:
        species_dist[d.species] = species_dist.get(d.species, 0) + 1
        if d.timestamp:
            hourly_heatmap[d.timestamp.hour]["count"] += 1
            day_key = d.timestamp.strftime("%Y-%m-%d")
            daily_series[day_key] = daily_series.get(day_key, 0) + 1
        idx = min(4, max(0, int(d.confidence * 5)))
        conf_bins[idx]["count"] += 1

    comparison = None
    if start_a and end_a and start_b and end_b:
        try:
            dt_sa = dt.datetime.fromisoformat(start_a)
            dt_ea = dt.datetime.fromisoformat(end_a) + dt.timedelta(days=1)
            dt_sb = dt.datetime.fromisoformat(start_b)
            dt_eb = dt.datetime.fromisoformat(end_b) + dt.timedelta(days=1)
            count_a = db.query(func.count(Detection.id)).filter(Detection.timestamp >= dt_sa, Detection.timestamp < dt_ea).scalar() or 0
            count_b = db.query(func.count(Detection.id)).filter(Detection.timestamp >= dt_sb, Detection.timestamp < dt_eb).scalar() or 0
            comparison = {"period_a_count": count_a, "period_b_count": count_b}
        except Exception:
            comparison = None

    return {
        "total_detections": len(dets),
        "species_distribution": [{"species": k, "count": v} for k, v in species_dist.items()],
        "hourly_activity": hourly_heatmap,
        "detections_over_time": [{"date": k, "count": v} for k, v in sorted(daily_series.items())],
        "confidence_distribution": conf_bins,
        "comparison": comparison,
    }


# ---------------------------------------------------------------------------
# 5. Media Gallery
# ---------------------------------------------------------------------------

@router.get("/media")
def get_media_gallery(db: Session = Depends(get_db)):
    items: List[Dict[str, Any]] = []
    seen_paths = set()

    assets = db.query(MediaAsset).order_by(desc(MediaAsset.timestamp)).limit(100).all()
    for a in assets:
        if a.file_path:
            seen_paths.add(a.file_path)
            rel = a.file_path.lstrip("/")
            items.append({
                "id": f"db-{a.id}",
                "media_type": a.media_type.value if hasattr(a.media_type, "value") else str(a.media_type),
                "url": f"/{rel}" if rel.startswith(("outputs/", "datasets/")) else a.file_path,
                "filename": os.path.basename(a.file_path),
                "caption": a.caption or "Captured Media",
                "timestamp": a.timestamp.isoformat(),
            })

    scan_dirs = [
        ("outputs/snapshots", "image", "/outputs/snapshots"),
        ("outputs/detections", "image", "/outputs/detections"),
        ("outputs/videos", "video", "/outputs/videos"),
        ("datasets/sample_images", "image", "/datasets/sample_images"),
        ("datasets/sample_videos", "video", "/datasets/sample_videos"),
    ]
    for rel_dir, mtype, url_prefix in scan_dirs:
        abs_dir = resolve_path(rel_dir)
        if os.path.isdir(abs_dir):
            for fname in sorted(os.listdir(abs_dir), reverse=True):
                if fname.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp", ".mp4", ".avi", ".mov")):
                    rel_path = f"{rel_dir}/{fname}"
                    if rel_path in seen_paths:
                        continue
                    full_p = os.path.join(abs_dir, fname)
                    mtime = dt.datetime.fromtimestamp(os.path.getmtime(full_p), tz=dt.timezone.utc).isoformat()
                    items.append({
                        "id": f"fs-{rel_path}",
                        "media_type": mtype,
                        "url": f"{url_prefix}/{fname}",
                        "filename": fname,
                        "caption": rel_dir.replace("_", " ").title(),
                        "timestamp": mtime,
                    })

    return {"count": len(items), "media": items}


# ---------------------------------------------------------------------------
# 6. Live Frame Inference (Cameras CRUD served by cameras router)
# ---------------------------------------------------------------------------

_frame_cursor: Dict[str, int] = {"sample": 0}


@router.get("/live/frame")
def get_live_camera_frame(
    source_type: str = Query("image_folder"),
    source_uri: Optional[str] = Query(None),
    confidence: float = Query(0.40),
    night_vision: bool = Query(False),
    thermal: bool = Query(False),
    run_detection: bool = Query(True),
    db: Session = Depends(get_db),
):
    """
    Captures a single frame from the requested video/image source, optionally runs YOLO detection
    and low-light enhancement, and returns base64 JPEG + detection metadata.
    """
    t0 = time.perf_counter()
    try:
        import cv2
        from detection.detector import get_detector
        from utils.image import enhance_night_vision
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"CV/YOLO stack unavailable in this runtime: {e}")

    frame = None
    effective_source = source_type

    if source_type == "image_folder":
        folder = resolve_path(source_uri or "datasets/sample_images")
        files = sorted(glob.glob(os.path.join(folder, "*.*")))
        files = [f for f in files if f.lower().endswith((".jpg", ".jpeg", ".png", ".bmp"))]
        if files:
            idx = _frame_cursor["sample"] % len(files)
            _frame_cursor["sample"] += 1
            frame = cv2.imread(files[idx])
    elif source_type == "video_file":
        vpath = resolve_path(source_uri or "datasets/sample_videos/sample.mp4")
        if os.path.exists(vpath):
            cap = cv2.VideoCapture(vpath)
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1)
            cap.set(cv2.CAP_PROP_POS_FRAMES, _frame_cursor["sample"] % max(1, total))
            _frame_cursor["sample"] += 3
            ok, f = cap.read()
            cap.release()
            if ok:
                frame = f
    elif source_type in ("usb", "rtsp", "ip_camera", "drone"):
        target: Any = 0 if source_type == "usb" else (source_uri or "")
        if source_type == "usb" and source_uri and source_uri.isdigit():
            target = int(source_uri)
        if source_type == "usb":
            from services.camera_pipeline import pipeline_manager
            worker_cam_id = f"usb_{target}" if str(target).isdigit() else "usb_0"
            if run_detection and not night_vision and not thermal:
                cached_jpg = pipeline_manager.get_worker_jpeg(worker_cam_id)
                if cached_jpg is not None:
                    cached_dets, w_fps = pipeline_manager.get_worker_detections(worker_cam_id)
                    b64_cached = base64.b64encode(cached_jpg).decode("ascii")
                    return {
                        "available": True,
                        "source_type": effective_source,
                        "image_base64": f"data:image/jpeg;base64,{b64_cached}",
                        "detections": cached_dets,
                        "count": len(cached_dets),
                        "detection_error": None,
                        "fps": w_fps or 15.0,
                        "capabilities": {"night_vision": True, "thermal": True},
                        "timestamp": time.time(),
                    }
            frame = pipeline_manager.get_worker_raw_frame(worker_cam_id)
        if frame is None and (target != "" or source_type == "usb"):
            cap = cv2.VideoCapture(target)
            if cap.isOpened():
                ok, f = cap.read()
                if ok:
                    frame = f
            cap.release()

    if frame is None:
        return {
            "available": False,
            "source_type": effective_source,
            "message": f"No active signal from source '{effective_source}'. Check camera device/URI or select Sample Trail Images.",
            "detections": [],
            "fps": 0.0,
            "capabilities": {"night_vision": True, "thermal": False},
        }

    if night_vision:
        frame = enhance_night_vision(frame)

    if thermal:
        try:
            from integrations.thermal import ThermalCameraInterface
            frame = ThermalCameraInterface(palette="ironbow").apply_colormap(frame)
        except Exception:
            pass

    detections_out = []
    detection_error: Optional[str] = None
    if run_detection:
        try:
            from services.camera_pipeline import pipeline_manager
            raw_dets, annotated = pipeline_manager.detect_frame(frame, conf=confidence, draw=True)
            frame = annotated
            for d in raw_dets:
                x1, y1, x2, y2 = d["bbox"]
                detections_out.append({
                    "detection_id": d.get("detection_id"),
                    "class_id": d["class_id"],
                    "class_name": d.get("class_name", d["species"]),
                    "species": d["species"],
                    "confidence": d["confidence"],
                    "bbox": [x1, y1, x2, y2],
                    "x1": x1,
                    "y1": y1,
                    "x2": x2,
                    "y2": y2,
                    "timestamp": d.get("timestamp"),
                    "camera_id": source_uri or source_type,
                })
        except Exception as det_exc:
            detection_error = str(det_exc)
            logger.warning(f"Live frame detection unavailable: {det_exc}")

    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to encode frame.")

    elapsed_s = max(0.001, time.perf_counter() - t0)
    b64 = base64.b64encode(buf.tobytes()).decode("ascii")
    return {
        "available": True,
        "source_type": effective_source,
        "image_base64": f"data:image/jpeg;base64,{b64}",
        "detections": detections_out,
        "count": len(detections_out),
        "detection_error": detection_error,
        "fps": round(1.0 / elapsed_s, 1),
        "capabilities": {"night_vision": True, "thermal": True},
        "timestamp": time.time(),
    }


class SnapshotSaveBody(BaseModel):
    image_base64: str
    camera_id: str = "live_cam"
    caption: str = "Manual Snapshot"


@router.post("/live/snapshot")
def save_live_snapshot(body: SnapshotSaveBody, db: Session = Depends(get_db)):
    raw = body.image_base64.split(",", 1)[-1]
    img_bytes = base64.b64decode(raw)
    dest_dir = resolve_path("outputs/snapshots")
    try:
        os.makedirs(dest_dir, exist_ok=True)
    except OSError:
        dest_dir = "/tmp/snapshots"
        os.makedirs(dest_dir, exist_ok=True)

    fname = f"snap_{body.camera_id}_{int(time.time())}.jpg"
    full_path = os.path.join(dest_dir, fname)
    with open(full_path, "wb") as f:
        f.write(img_bytes)

    rel_path = f"outputs/snapshots/{fname}"
    asset = MediaAsset(
        media_type=MediaType.IMAGE,
        file_path=rel_path,
        caption=body.caption,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return {"status": "saved", "id": asset.id, "url": f"/{rel_path}", "filename": fname}


# ---------------------------------------------------------------------------
# 7. Model Switching, Dataset Upload & Metrics (Status/Start served by reports_models router)
# ---------------------------------------------------------------------------

class ModelSwitchBody(BaseModel):
    model_type: str  # yolo11 | yolov8
    model_path: Optional[str] = None


@router.post("/training/model")
def switch_detection_model(body: ModelSwitchBody):
    from services.camera_pipeline import pipeline_manager

    mtype = body.model_type.lower()
    if mtype not in ("yolo11", "yolov8"):
        raise HTTPException(status_code=400, detail="model_type must be 'yolo11' or 'yolov8'")
    target_path = body.model_path or ("models/yolo11n.pt" if mtype == "yolo11" else "models/yolov8n.pt")
    _runtime_state["active_model_type"] = mtype
    _runtime_state["active_model_path"] = target_path
    if os.path.exists(target_path):
        pipeline_manager.activate_model(model_path=target_path)
    return {
        "status": "updated",
        "active_model_type": mtype,
        "active_model_path": target_path,
    }


@router.post("/training/dataset")
async def upload_training_dataset(file: UploadFile = File(...)):
    safe_name = sanitize_filename(file.filename or "dataset.zip")
    dest_dir = resolve_path("datasets/uploaded")
    os.makedirs(dest_dir, exist_ok=True)
    dest_path = os.path.join(dest_dir, safe_name)
    content = await file.read()
    with open(dest_path, "wb") as f:
        f.write(content)
    return {"status": "uploaded", "filename": safe_name, "path": f"datasets/uploaded/{safe_name}", "size_bytes": len(content)}


@router.get("/training/metrics")
def get_training_evaluation_metrics():
    """Reads real evaluation metrics from outputs/evaluation/**/metrics.json if present."""
    eval_dir = resolve_path("outputs/evaluation")
    metrics_files = sorted(glob.glob(os.path.join(eval_dir, "**", "metrics.json"), recursive=True), reverse=True)
    if not metrics_files:
        return {
            "has_metrics": False,
            "message": "No evaluation runs found in outputs/evaluation/. Run training.evaluate to generate mAP, precision, recall, and confusion matrix.",
            "metrics": None,
            "confusion_matrix_url": None,
        }

    latest_file = metrics_files[0]
    with open(latest_file, "r", encoding="utf-8") as f:
        metrics_data = json.load(f)

    run_dir = os.path.dirname(latest_file)
    cm_path = os.path.join(run_dir, "confusion_matrix.png")
    cm_url = None
    if os.path.exists(cm_path):
        rel_cm = os.path.relpath(cm_path, resolve_path("outputs"))
        cm_url = f"/outputs/{rel_cm}"

    return {
        "has_metrics": True,
        "metrics": metrics_data,
        "confusion_matrix_url": cm_url,
    }


# ---------------------------------------------------------------------------
# 8. Settings & Geofence
# ---------------------------------------------------------------------------

@router.get("/settings")
def get_all_settings():
    _init_runtime_from_config()
    cfg = load_config()
    return {
        "detection": {
            "model_type": _runtime_state["active_model_type"],
            "model_path": _runtime_state["active_model_path"],
            "confidence_threshold": _runtime_state["confidence_threshold"],
            "iou_threshold": _runtime_state["iou_threshold"],
        },
        "bms_thresholds": bms_manager.update_thresholds({}),
        "geofence_polygon": _runtime_state["geofence_polygon"],
        "api": {
            "host": getattr(cfg.api, "host", "0.0.0.0"),
            "port": getattr(cfg.api, "port", 8000),
        },
    }


@router.put("/settings")
def update_all_settings(payload: Dict[str, Any]):
    _init_runtime_from_config()
    if "detection" in payload:
        det = payload["detection"]
        if "confidence_threshold" in det:
            _runtime_state["confidence_threshold"] = float(det["confidence_threshold"])
        if "iou_threshold" in det:
            _runtime_state["iou_threshold"] = float(det["iou_threshold"])
        if "model_type" in det:
            _runtime_state["active_model_type"] = str(det["model_type"])
    if "bms_thresholds" in payload:
        bms_manager.update_thresholds(payload["bms_thresholds"])
    if "geofence_polygon" in payload and isinstance(payload["geofence_polygon"], list):
        _runtime_state["geofence_polygon"] = payload["geofence_polygon"]
    return get_all_settings()


# ---------------------------------------------------------------------------
# 9. Honest System Status (Implemented vs Planned)
# ---------------------------------------------------------------------------

@router.get("/system/status")
def get_honest_system_status(db: Session = Depends(get_db)):
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    yolo_ok = False
    device_name = "CPU"
    try:
        import importlib.util
        from utils.device import get_device_info
        dinfo = get_device_info()
        device_name = dinfo.get("current_device_name", "CPU")
        yolo_ok = importlib.util.find_spec("ultralytics") is not None
    except Exception:
        yolo_ok = False

    bms_snap = bms_manager.get_snapshot()

    from services.camera_pipeline import pipeline_manager
    from services.alert_service import alert_service

    det_obj = pipeline_manager.detector
    is_coco = bool(getattr(det_obj, "is_coco_model", True)) if det_obj else True
    beh_clf = pipeline_manager.behavior_classifier
    beh_is_model = bool(beh_clf and beh_clf.is_trained)
    anom_det = pipeline_manager.anomaly_detector
    anom_is_model = bool(anom_det and anom_det.iforest.is_fitted)
    notif_configured = bool(
        (alert_service.email_notifier.user and alert_service.email_notifier.password)
        or (alert_service.telegram_notifier.bot_token and alert_service.telegram_notifier.chat_id)
        or getattr(alert_service.sms_notifier, "is_configured", False)
    )

    modules = [
        {
            "id": "detection",
            "name": "Object & Animal Detection (YOLO11 / YOLOv8)",
            "status": "implemented" if yolo_ok else "degraded",
            "healthy": yolo_ok,
            "details": (
                f"{pipeline_manager.active_model_path} on {device_name} "
                f"({'pretrained COCO classes (not custom wild-species weights)' if is_coco else 'custom wildlife model'})"
            ),
        },
        {
            "id": "video_sources",
            "name": "Multi-Source Video Ingestion",
            "status": "implemented",
            "healthy": True,
            "details": "utils/video_sources.py + CameraWorker background pipelines (USB, RTSP, IP, Drone, File, Folder)",
        },
        {
            "id": "database",
            "name": "PostgreSQL / SQLAlchemy Persistence",
            "status": "implemented" if db_ok else "degraded",
            "healthy": db_ok,
            "details": "database/models.py & database/crud.py connected" if db_ok else "Database unavailable",
        },
        {
            "id": "bms",
            "name": "ESP32-S3 BMS Bridge (BQ76930 + INA228)",
            "status": "implemented",
            "healthy": True,
            "details": f"Active source: {bms_snap.get('source')} (simulated={bms_snap.get('is_simulated')})",
        },
        {
            "id": "tracking",
            "name": "Multi-Object Tracking (ByteTrack)",
            "status": "implemented",
            "healthy": True,
            "details": "Persistent ByteTrack via supervision + SpeedEstimator active on /track and camera workers",
        },
        {
            "id": "behavior",
            "name": "Behavior Recognition",
            "status": "implemented" if beh_is_model else "partial",
            "healthy": True,
            "details": "Trained neural sequence model active" if beh_is_model else "Kinematic rule_based fallback active (LSTM/Transformer weights optional)",
        },
        {
            "id": "anomaly",
            "name": "Anomaly Detection",
            "status": "implemented" if anom_is_model else "partial",
            "healthy": True,
            "details": "Isolation Forest + domain rules active" if anom_is_model else "Domain kinematic rules active",
        },
        {
            "id": "notifications",
            "name": "Notifications (Email / Telegram / SMS)",
            "status": "implemented" if notif_configured else "partial",
            "healthy": True,
            "details": "External dispatcher active" if notif_configured else "Dispatch pipeline ready; SMTP/Telegram/Twilio credentials not set in .env",
        },
        {
            "id": "reports",
            "name": "Automated PDF / CSV Reports",
            "status": "implemented",
            "healthy": True,
            "details": "ReportLab/CSV generator API mounted at /report & /report/generate",
        },
    ]

    return {
        "database_connected": db_ok,
        "compute_device": device_name,
        "bms_source": bms_snap.get("source"),
        "detection_mode": "pretrained_coco" if is_coco else "custom_wildlife",
        "is_custom_wildlife_model": not is_coco,
        "modules": modules,
    }
