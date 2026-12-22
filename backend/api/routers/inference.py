"""
Detection, Async Upload Jobs, and Persistent ByteTrack Tracking Router.

Endpoints:
- POST /detect
- POST /upload
- GET /jobs/{job_id}
- POST /track
- GET /track/{animal_id}
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from api.dependencies import Principal, require_viewer
from api.websocket import detection_ws_manager
from database import crud
from database.database import get_db
from database.models import Animal, TrackingEvent
from detection.detector import DetectionResult
from detection.georeference import project_bbox_to_ground_gps
from services.camera_pipeline import pipeline_manager
from services.job_service import job_service
from utils.image import encode_image_to_base64
from utils.security import (
    ALLOWED_EXTENSIONS,
    MAX_IMAGE_SIZE_BYTES,
    MAX_VIDEO_SIZE_BYTES,
    sanitize_filename,
    validate_file_upload,
)

router = APIRouter(tags=["Detection & Tracking"])


@router.post("/detect", summary="Detect wildlife and objects in uploaded image and return annotated result")
async def detect_image(
    file: UploadFile = File(...),
    conf: Optional[float] = Query(None, ge=0.05, le=0.99, description="Confidence threshold"),
    confidence_threshold_q: Optional[float] = Query(None, alias="confidence_threshold", ge=0.05, le=0.99),
    confidence_threshold_f: Optional[float] = Form(None, alias="confidence_threshold"),
    conf_f: Optional[float] = Form(None, alias="conf"),
    camera_id_q: Optional[str] = Query(None, alias="camera_id"),
    camera_id_f: Optional[str] = Form(None, alias="camera_id"),
    uav_lat: Optional[float] = Query(None, ge=-90.0, le=90.0),
    uav_lon: Optional[float] = Query(None, ge=-180.0, le=180.0),
    uav_alt_m: Optional[float] = Query(None, ge=1.0, le=1000.0),
    heading_deg: float = Query(0.0, ge=0.0, le=360.0),
    gimbal_pitch_deg: float = Query(-45.0, ge=-90.0, le=10.0),
    return_image: bool = Query(True),
    track: bool = Query(False, description="Run persistent ByteTrack tracking on frame"),
    analyze_threats: bool = Query(False, description="Run multi-frame wildlife threat detection"),
    log_db: bool = Query(True, description="Persist detections to DB (disable for high-rate live preview frames)"),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    t0 = time.perf_counter()
    contents = await file.read()
    filename = sanitize_filename(file.filename or "frame.jpg")
    ok, msg = validate_file_upload(filename, len(contents), is_video=False)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    eff_cam = camera_id_f or camera_id_q or "api_upload"
    raw_conf = conf or conf_f or confidence_threshold_f or confidence_threshold_q
    eff_conf = float(raw_conf) if raw_conf is not None else pipeline_manager.default_confidence
    eff_conf = max(0.05, min(0.99, eff_conf))

    def _run_sync_pipeline() -> Dict[str, Any]:
        arr = np.frombuffer(contents, np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return {"decode_error": True}

        detections, annotated = pipeline_manager.detect_frame(frame, conf=eff_conf, draw=return_image)
        img_h, img_w = frame.shape[:2]
        threat_level = "GREEN"
        threat_type: Optional[str] = None
        incident_id: Optional[str] = None

        if track or analyze_threats:
            raw_det_objs = [
                DetectionResult(
                    species=d["species"],
                    confidence=float(d["confidence"]),
                    x1=float(d["x1"]),
                    y1=float(d["y1"]),
                    x2=float(d["x2"]),
                    y2=float(d["y2"]),
                    class_id=int(d["class_id"]),
                )
                for d in detections
            ]
            tracker = pipeline_manager.get_tracker(eff_cam)
            tracked_objs = tracker.update(raw_det_objs, frame=frame)
            if track and tracked_objs:
                # Attach persistent tracking_id & speed_mps by best center proximity per species
                used = set()
                for d in detections:
                    dcx = (float(d["x1"]) + float(d["x2"])) * 0.5
                    dcy = (float(d["y1"]) + float(d["y2"])) * 0.5
                    best_t = None
                    best_dist = 1e9
                    for t_obj in tracked_objs:
                        if t_obj.tracking_id in used:
                            continue
                        dist = abs(t_obj.current_position[0] - dcx) + abs(t_obj.current_position[1] - dcy)
                        if dist < best_dist:
                            best_dist = dist
                            best_t = t_obj
                    if best_t is not None and best_dist < 140.0:
                        used.add(best_t.tracking_id)
                        d["tracking_id"] = int(best_t.tracking_id)
                        d["speed_mps"] = round(float(best_t.speed), 3)

            if analyze_threats:
                try:
                    from services.threat_service import threat_service

                    gps_pair = (float(uav_lat), float(uav_lon)) if (uav_lat is not None and uav_lon is not None) else None
                    t_res = threat_service.analyze_frame(
                        camera_id=eff_cam,
                        frame=frame,
                        tracked_objects=tracked_objs,
                        raw_detections=raw_det_objs,
                        gps_coords=gps_pair,
                        broadcast_ws=True,
                    )
                    threat_level = str(t_res.get("alert_level") or "GREEN")
                    if t_res.get("primary") is not None:
                        threat_type = t_res["primary"].threat_type
                    if t_res.get("incident") is not None:
                        incident_id = t_res["incident"].get("incident_id")
                except Exception:
                    pass

        return {
            "decode_error": False,
            "detections": detections,
            "annotated": annotated,
            "img_h": img_h,
            "img_w": img_w,
            "alert_level": threat_level,
            "threat_type": threat_type,
            "incident_id": incident_id,
        }

    pipe_out = await asyncio.to_thread(_run_sync_pipeline)
    if pipe_out.get("decode_error"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unable to decode uploaded image.")

    detections = pipe_out["detections"]
    annotated = pipe_out["annotated"]
    img_h = pipe_out["img_h"]
    img_w = pipe_out["img_w"]
    has_uav_gps = uav_lat is not None and uav_lon is not None
    for d in detections:
        d["camera_id"] = eff_cam
        if has_uav_gps:
            geo = project_bbox_to_ground_gps(
                bbox=d["bbox"],
                image_width=img_w,
                image_height=img_h,
                uav_lat=float(uav_lat),
                uav_lon=float(uav_lon),
                rel_alt_m=float(uav_alt_m or 50.0),
                heading_deg=heading_deg,
                gimbal_pitch_deg=gimbal_pitch_deg,
            )
            d["ground_gps"] = geo
            d["gps_lat"] = geo["target_lat"]
            d["gps_lon"] = geo["target_lon"]

    out_path = ""
    if return_image:
        out_dir = "outputs/detections"
        os.makedirs(out_dir, exist_ok=True)
        out_name = f"det_{uuid.uuid4().hex[:8]}_{filename}"
        out_path = os.path.join(out_dir, out_name)
        cv2.imwrite(out_path, annotated)

    if log_db:
        for d in detections:
            det_gps = (float(d["gps_lat"]), float(d["gps_lon"]), float(uav_alt_m or 0.0)) if has_uav_gps else None
            crud.log_detection(
                db=db,
                species=d["species"],
                confidence=d["confidence"],
                bbox=tuple(d["bbox"]),
                camera_id=eff_cam,
                gps=det_gps,
                image_path=out_path if return_image else None,
            )

    await detection_ws_manager.broadcast(
        {
            "type": "detection",
            "camera_id": eff_cam,
            "count": len(detections),
            "detections": detections,
            "alert_level": pipe_out["alert_level"],
            "threat_type": pipe_out["threat_type"],
        }
    )

    b64 = encode_image_to_base64(annotated) if return_image else None
    det_obj = pipeline_manager.detector
    is_coco = bool(getattr(det_obj, "is_coco_model", True))
    model_names = getattr(det_obj, "model_names", {}) or {}
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "count": len(detections),
        "detections": detections,
        "camera_id": eff_cam,
        "confidence_threshold": eff_conf,
        "inference_ms": latency_ms,
        "alert_level": pipe_out["alert_level"],
        "threat_type": pipe_out["threat_type"],
        "incident_id": pipe_out["incident_id"],
        "model_type": pipeline_manager.active_model_type,
        "model_path": pipeline_manager.active_model_path,
        "detection_mode": "pretrained_coco" if is_coco else "custom_wildlife",
        "is_custom_wildlife_model": not is_coco,
        "supported_classes_count": len(model_names),
        "annotated_image_url": f"/{out_path}" if return_image else None,
        "annotated_image_b64": b64,
        "image_base64": f"data:image/jpeg;base64,{b64}" if b64 else None,
    }


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED, summary="Upload image or video for async detection/tracking job")
async def upload_media_async(
    file: UploadFile = File(...),
    camera_id: str = Query("upload_01"),
    conf: float = Query(0.40, ge=0.05, le=0.99),
    frame_skip: int = Query(3, ge=1, le=30),
    _principal: Principal = Depends(require_viewer),
):
    filename = sanitize_filename(file.filename or "upload.jpg")
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported extension '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}",
        )

    is_video = ext in {".mp4", ".avi", ".mov", ".mkv"}
    contents = await file.read()
    valid, err_msg = validate_file_upload(filename, len(contents), is_video=is_video)
    if not valid:
        limit_mb = (MAX_VIDEO_SIZE_BYTES if is_video else MAX_IMAGE_SIZE_BYTES) / (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE if len(contents) > (MAX_VIDEO_SIZE_BYTES if is_video else MAX_IMAGE_SIZE_BYTES) else status.HTTP_400_BAD_REQUEST,
            detail=f"{err_msg} (limit: {limit_mb:.0f} MB)",
        )

    upload_dir = "outputs/uploads"
    os.makedirs(upload_dir, exist_ok=True)
    dest_path = os.path.join(upload_dir, f"{uuid.uuid4().hex[:8]}_{filename}")
    with open(dest_path, "wb") as fh:
        fh.write(contents)

    job_info = job_service.create_upload_job(
        file_path=dest_path,
        filename=filename,
        camera_id=camera_id,
        conf=conf,
        frame_skip=frame_skip,
    )
    return job_info


@router.get("/jobs/{job_id}", summary="Check status and results of an async upload job")
def get_job_status(
    job_id: str,
    _principal: Principal = Depends(require_viewer),
):
    job = job_service.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Job '{job_id}' not found.")
    return job


@router.post("/track", summary="Run persistent ByteTrack tracking on detections or uploaded frame")
async def post_track(
    request: Request,
    file: Optional[UploadFile] = File(None),
    camera_id: str = Query("cam_01"),
    frame_number: int = Query(0, ge=0),
    conf: float = Query(0.40, ge=0.05, le=0.99),
    meters_per_pixel: float = Query(0.05, gt=0.0, le=10.0),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    """
    Accepts either:
    - multipart/form-data image `file` -> runs YOLO + ByteTrack persistent tracking
    - application/json `{"detections": [...], "camera_id": "...", "meters_per_pixel": 0.05}` -> tracks provided detections
    """
    tracker = pipeline_manager.get_tracker(camera_id)
    tracker.speed_estimator.meters_per_pixel = meters_per_pixel

    if file is not None:
        contents = await file.read()
        arr = np.frombuffer(contents, np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid image file.")
        _, tracked_list = pipeline_manager.detect_and_track_frame(
            frame=frame,
            tracker=tracker,
            frame_number=frame_number,
            conf=conf,
            meters_per_pixel=meters_per_pixel,
        )
    else:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide either a multipart image 'file' or JSON body with 'detections'.",
            )
        camera_id = str(body.get("camera_id", camera_id))
        meters_per_pixel = float(body.get("meters_per_pixel", meters_per_pixel))
        frame_number = int(body.get("frame_number", frame_number))
        tracker = pipeline_manager.get_tracker(camera_id)
        tracker.speed_estimator.meters_per_pixel = meters_per_pixel

        det_objs = []
        for d in body.get("detections", []):
            raw_bbox = d.get("bbox")
            if raw_bbox is None:
                raw_bbox = [d.get("x1", 0.0), d.get("y1", 0.0), d.get("x2", 100.0), d.get("y2", 100.0)]
            det_objs.append(
                DetectionResult.create(
                    class_id=int(d.get("class_id", 0)),
                    species=str(d.get("species", "wildlife")),
                    confidence=float(d.get("confidence", 0.85)),
                    bbox=tuple(float(x) for x in raw_bbox[:4]),  # type: ignore[arg-type]
                    frame_number=frame_number,
                )
            )
        tracked_objs = tracker.update(det_objs, frame_number=frame_number)
        tracked_list = [
            {
                "tracking_id": t.tracking_id,
                "species": t.species,
                "bbox": list(t.bbox),
                "position": list(t.current_position),
                "speed_mps": round(float(t.speed), 3),
                "distance_travelled_m": round(float(t.distance_travelled), 3),
                "trail": [list(pt) for pt in t.trajectory],
                "confidence": round(float(t.confidence), 4),
            }
            for t in tracked_objs
        ]

    for item in tracked_list:
        animal = crud.get_or_create_animal(
            db, track_uid=f"trk_{item['tracking_id']}", species=item["species"]
        )
        crud.log_tracking_event(
            db,
            animal_id=animal.id,
            tracking_id=item["tracking_id"],
            pos=tuple(item["position"]),  # type: ignore[arg-type]
            speed_mps=item["speed_mps"],
            distance_travelled_m=item["distance_travelled_m"],
            camera_id=camera_id,
        )

    return {
        "tracker": "bytetrack",
        "camera_id": camera_id,
        "meters_per_pixel": meters_per_pixel,
        "tracked_count": len(tracked_list),
        "tracked": tracked_list,
        "tracks": tracked_list,
    }


@router.get("/track/{animal_id}", summary="Get persistent track summary, speed, and movement trail")
def get_track_by_animal(
    animal_id: int,
    limit: int = Query(100, ge=1, le=1000),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    animal = db.query(Animal).filter(Animal.track_uid == f"trk_{animal_id}").first()
    if animal is None:
        trk = (
            db.query(TrackingEvent)
            .filter(TrackingEvent.tracking_id == animal_id)
            .order_by(TrackingEvent.timestamp.desc())
            .first()
        )
        if trk is not None:
            animal = db.query(Animal).filter(Animal.id == trk.animal_id).first()
    if animal is None:
        animal = db.query(Animal).filter(Animal.id == animal_id).first()
    if animal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Tracked animal '{animal_id}' not found.")

    events = (
        db.query(TrackingEvent)
        .filter(TrackingEvent.animal_id == animal.id)
        .order_by(TrackingEvent.timestamp.desc())
        .limit(limit)
        .all()
    )
    events = list(reversed(events))
    latest = events[-1] if events else None
    trail = [[e.pos_x, e.pos_y, e.timestamp.isoformat(), e.speed_mps] for e in events]

    return {
        "animal_id": animal.id,
        "track_uid": animal.track_uid,
        "tracking_id": latest.tracking_id if latest else animal_id,
        "species": animal.species,
        "position": [latest.pos_x, latest.pos_y] if latest else None,
        "speed_mps": round(float(latest.speed_mps), 3) if latest else 0.0,
        "distance_travelled_m": round(float(latest.distance_travelled_m), 3) if latest else 0.0,
        "camera_id": latest.camera_id if latest else None,
        "trail_points": len(trail),
        "trail": trail,
    }
