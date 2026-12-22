"""
Live MJPEG Streaming, Camera CRUD + Start/Stop, Geofence CRUD, and WebSocket Router.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import glob
import json
import os
import time
from typing import Any, Dict, List, Optional

import cv2
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from api.dependencies import Principal, require_admin, require_viewer, verify_ws_api_key
from api.websocket import detection_ws_manager, telemetry_ws_manager, ws_manager
from database.database import get_db
from database.models import Camera, CameraType, Geofence
from schemas import CameraCreateSchema, CameraUpdateSchema, GeofenceCreateSchema
from services.bms_service import bms_service
from services.camera_pipeline import pipeline_manager
from utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["Cameras, Live & Geofences"])


def _camera_to_dict(c: Camera, worker_map: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    w = (worker_map or {}).get(c.camera_id)
    return {
        "id": c.id,
        "camera_id": c.camera_id,
        "name": c.name,
        "camera_type": c.camera_type.value if hasattr(c.camera_type, "value") else str(c.camera_type),
        "url": c.url,
        "fps": c.fps,
        "resolution_w": c.resolution_w,
        "resolution_h": c.resolution_h,
        "meters_per_pixel": c.meters_per_pixel if c.meters_per_pixel is not None else 0.05,
        "gps_lat": c.gps_lat,
        "gps_lon": c.gps_lon,
        "gps_alt": c.gps_alt,
        "is_active": c.is_active,
        "active": c.is_active,
        "night_vision_enabled": c.night_vision_enabled,
        "status": w["status"] if w else (c.status or "stopped"),
        "frames_processed": w["frames_processed"] if w else 0,
        "last_error": w["last_error"] if w else None,
        "last_ping": c.last_ping.isoformat() if c.last_ping else None,
    }


def _grab_fallback_jpeg(camera: Optional[Camera]) -> Optional[bytes]:
    """Reads a single frame from image_folder / video_file when worker has not produced one yet."""
    if camera is None:
        return None
    ctype = camera.camera_type.value if hasattr(camera.camera_type, "value") else str(camera.camera_type)
    uri = camera.url
    frame = None

    if ctype == "image_folder" and os.path.isdir(uri):
        imgs = sorted(glob.glob(os.path.join(uri, "*.*")))
        imgs = [p for p in imgs if p.lower().endswith((".jpg", ".jpeg", ".png", ".bmp"))]
        if imgs:
            frame = cv2.imread(imgs[0])
    elif ctype == "video_file" and os.path.exists(uri):
        cap = cv2.VideoCapture(uri)
        ok, f = cap.read()
        cap.release()
        if ok:
            frame = f

    if frame is not None:
        _, annotated = pipeline_manager.detect_frame(frame, draw=True)
        ok_jpg, buf = cv2.imencode(".jpg", annotated)
        if ok_jpg:
            return buf.tobytes()
    return None


@router.get("/live", summary="Live low-latency MJPEG stream when ?camera_id= is provided, or live system JSON")
async def live_stream_or_status(
    camera_id: Optional[str] = Query(None, description="Camera ID for MJPEG video stream"),
    max_frames: Optional[int] = Query(None, ge=1, le=500, description="Optional frame cap for clients/tests"),
    night_vision: bool = Query(False),
    thermal: bool = Query(False),
    conf: Optional[float] = Query(None, ge=0.05, le=0.99),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    if camera_id is None:
        return {
            "status": "online",
            "active_ws_detections": len(detection_ws_manager.active_connections),
            "active_ws_telemetry": len(telemetry_ws_manager.active_connections),
            "active_ws_live": len(ws_manager.active_connections),
            "workers": pipeline_manager.get_workers_status(),
        }

    cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
    if cam is None and pipeline_manager.get_worker_jpeg(camera_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera '{camera_id}' not found.")

    if conf is not None:
        w_obj = pipeline_manager._workers.get(camera_id)
        if w_obj is not None:
            w_obj.confidence_threshold = conf

    async def mjpeg_generator():
        sent = 0
        last_seq = -1
        fallback_bytes = None
        while max_frames is None or sent < max_frames:
            seq, jpg = pipeline_manager.get_worker_frame_packet(camera_id)
            if jpg is not None and (night_vision or thermal):
                raw = pipeline_manager.get_worker_raw_frame(camera_id)
                if raw is not None:
                    frame = raw
                    if night_vision:
                        from utils.image import enhance_night_vision
                        frame = enhance_night_vision(frame)
                    if thermal:
                        try:
                            from integrations.thermal import ThermalCameraInterface
                            frame = ThermalCameraInterface(palette="ironbow").apply_colormap(frame)
                        except Exception:
                            pass
                    ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
                    if ok_enc:
                        jpg = buf.tobytes()

            if jpg is None:
                if fallback_bytes is None:
                    fallback_bytes = _grab_fallback_jpeg(cam)
                jpg = fallback_bytes

            if jpg is not None and (seq != last_seq or seq == 0 or max_frames is not None):
                last_seq = seq
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(jpg)}\r\n\r\n".encode("ascii")
                    + jpg
                    + b"\r\n"
                )
                sent += 1
                await asyncio.sleep(0.015)
            else:
                if max_frames is not None:
                    break
                await asyncio.sleep(0.02)

    return StreamingResponse(
        mjpeg_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/cameras", summary="List registered cameras and live worker states")
def list_all_cameras(
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    workers = {w["camera_id"]: w for w in pipeline_manager.get_workers_status()}
    cams = db.query(Camera).order_by(Camera.id.asc()).all()
    return {
        "cameras": [_camera_to_dict(c, workers) for c in cams],
        "count": len(cams),
    }


@router.post("/cameras", status_code=status.HTTP_201_CREATED, summary="Register a camera source")
def create_camera(
    body: CameraCreateSchema,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = db.query(Camera).filter(Camera.camera_id == body.camera_id).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Camera '{body.camera_id}' already exists.")
    try:
        ctype = CameraType(body.camera_type.lower())
    except ValueError:
        ctype = CameraType.RTSP

    cam = Camera(
        camera_id=body.camera_id,
        name=body.name,
        camera_type=ctype,
        url=body.url,
        fps=body.fps,
        resolution_w=body.resolution_w,
        resolution_h=body.resolution_h,
        gps_lat=body.gps_lat,
        gps_lon=body.gps_lon,
        gps_alt=body.gps_alt,
        meters_per_pixel=body.meters_per_pixel,
        night_vision_enabled=body.night_vision_enabled,
        status="stopped",
        is_active=True,
    )
    db.add(cam)
    db.commit()
    db.refresh(cam)
    return _camera_to_dict(cam)


@router.get("/cameras/{camera_id}", summary="Get single camera details")
def get_camera(
    camera_id: str,
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
    if cam is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera '{camera_id}' not found.")
    workers = {w["camera_id"]: w for w in pipeline_manager.get_workers_status()}
    return _camera_to_dict(cam, workers)


@router.put("/cameras/{camera_id}", summary="Update camera configuration")
def update_camera(
    camera_id: str,
    body: CameraUpdateSchema,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
    if cam is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera '{camera_id}' not found.")
    for field, val in body.model_dump(exclude_unset=True).items():
        setattr(cam, field, val)
    db.commit()
    db.refresh(cam)
    return _camera_to_dict(cam)


@router.delete("/cameras/{camera_id}", summary="Stop and delete a camera")
def delete_camera(
    camera_id: str,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
    if cam is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera '{camera_id}' not found.")
    pipeline_manager.stop_camera(camera_id)
    db.delete(cam)
    db.commit()
    return {"status": "deleted", "camera_id": camera_id}


@router.post("/cameras/{camera_id}/start", summary="Start background detection/tracking worker for camera")
def start_camera_worker(
    camera_id: str,
    _admin: Principal = Depends(require_admin),
):
    try:
        return pipeline_manager.start_camera(camera_id)
    except KeyError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera '{camera_id}' not found.")


@router.post("/cameras/{camera_id}/stop", summary="Stop background detection/tracking worker for camera")
def stop_camera_worker(
    camera_id: str,
    _admin: Principal = Depends(require_admin),
):
    return pipeline_manager.stop_camera(camera_id)


# ---------------------------------------------------------------------------
# Geofence CRUD
# ---------------------------------------------------------------------------

@router.get("/geofences", summary="List configured geofence zones")
def list_geofences(
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    rows = db.query(Geofence).order_by(Geofence.id.asc()).all()
    return {
        "geofences": [
            {
                "id": g.id,
                "name": g.name,
                "zone_type": g.zone_type,
                "polygon": json.loads(g.polygon_json or "[]"),
                "center_lat": g.center_lat,
                "center_lon": g.center_lon,
                "radius_m": g.radius_m,
                "is_active": g.is_active,
                "created_at": g.created_at.isoformat(),
            }
            for g in rows
        ]
    }


@router.post("/geofences", status_code=status.HTTP_201_CREATED, summary="Create or update a geofence zone")
def create_geofence(
    body: GeofenceCreateSchema,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = db.query(Geofence).filter(Geofence.name == body.name).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Geofence '{body.name}' already exists.")
    gf = Geofence(
        name=body.name,
        zone_type=body.zone_type,
        polygon_json=json.dumps(body.polygon),
        center_lat=body.center_lat,
        center_lon=body.center_lon,
        radius_m=body.radius_m,
        is_active=body.is_active,
    )
    db.add(gf)
    db.commit()
    db.refresh(gf)
    return {
        "id": gf.id,
        "name": gf.name,
        "zone_type": gf.zone_type,
        "polygon": body.polygon,
        "is_active": gf.is_active,
    }


@router.delete("/geofences/{geofence_id}", summary="Delete a geofence zone")
def delete_geofence(
    geofence_id: int,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    gf = db.query(Geofence).filter(Geofence.id == geofence_id).first()
    if gf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Geofence not found.")
    db.delete(gf)
    db.commit()
    return {"status": "deleted", "id": geofence_id}


# ---------------------------------------------------------------------------
# WebSockets
# ---------------------------------------------------------------------------

@router.websocket("/ws/detections")
async def ws_detections(websocket: WebSocket):
    if not await verify_ws_api_key(websocket):
        await websocket.close(code=1008)
        return
    await detection_ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        detection_ws_manager.disconnect(websocket)
    except Exception:
        detection_ws_manager.disconnect(websocket)


@router.websocket("/ws/telemetry")
async def ws_telemetry(websocket: WebSocket):
    if not await verify_ws_api_key(websocket):
        await websocket.close(code=1008)
        return
    await telemetry_ws_manager.connect(websocket)
    try:
        while True:
            await websocket.send_json(bms_service.get_latest())
            await asyncio.sleep(2.0)
    except WebSocketDisconnect:
        telemetry_ws_manager.disconnect(websocket)
    except Exception:
        telemetry_ws_manager.disconnect(websocket)


@router.websocket("/ws/live")
async def ws_live(websocket: WebSocket):
    if not await verify_ws_api_key(websocket):
        await websocket.close(code=1008)
        return
    await ws_manager.connect(websocket)
    try:
        while True:
            _ = await websocket.receive_text()
            await websocket.send_json({"status": "alive", "timestamp": time.time()})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
