"""
Modular FastAPI Router & WebSocket endpoint for the Drone Ground Control Station (GCS).

Routes (all mounted under /gcs, plus WS /ws/gcs):
- GET  /gcs/state
- POST /gcs/connect
- POST /gcs/disconnect
- POST /gcs/command
- GET/PUT /gcs/safety
- GET  /gcs/missions
- POST /gcs/mission/upload
- POST /gcs/mission/{mission_id}/start
- POST /gcs/mission/{mission_id}/pause
- GET  /gcs/wildlife
- POST /gcs/wildlife/simulate
- POST /gcs/simulator/fault
- GET  /gcs/logs
- WS   /ws/gcs
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.dependencies import Principal, require_admin, require_viewer, verify_ws_api_key
from database.database import get_db, session_scope
from database.models import Geofence
from .alerts_engine import gcs_alerts_engine
from .bms_adapter import build_gcs_battery_snapshot
from .mavlink_client import mavlink_manager
from .mission_manager import save_mission, serialize_mission
from .models import GCSCommandAudit, GCSFlightLog, GCSMission
from .ros2_bridge import ros2_bridge
from .safety_guard import safety_guard
from .schemas import (
    GCSCommandSchema,
    GCSConnectSchema,
    GCSSafetyConfigSchema,
    MissionUploadSchema,
    SimFaultSchema,
    SimWildlifeTriggerSchema,
)
from .wildlife_bridge import get_wildlife_summary, record_simulated_wildlife_detection

router = APIRouter(tags=["Drone Ground Control Station (GCS)"])


def _load_active_geofences(db: Session) -> List[List[List[float]]]:
    polys: List[List[List[float]]] = []
    for gf in db.query(Geofence).filter(Geofence.is_active == True).all():
        try:
            pts = json.loads(gf.polygon_json or "[]")
            if isinstance(pts, list) and len(pts) >= 3:
                polys.append(pts)
        except Exception:
            pass
    return polys


def _ensure_flight_log(db: Session, mode: str, uri: str) -> None:
    active = db.query(GCSFlightLog).filter(GCSFlightLog.ended_at.is_(None)).first()
    if active is None:
        db.add(
            GCSFlightLog(
                flight_uid=f"flt_{uuid.uuid4().hex[:8]}",
                mode=mode,
                connection_uri=uri,
                started_at=dt.datetime.now(dt.timezone.utc),
            )
        )
        db.commit()


def _build_state_snapshot(db: Session) -> Dict[str, Any]:
    telem = mavlink_manager.get_telemetry()
    battery = build_gcs_battery_snapshot(
        telem,
        low_pct=safety_guard.config.low_battery_pct,
        critical_pct=safety_guard.config.critical_battery_pct,
        high_temp_c=safety_guard.config.high_temp_c,
    )
    geofences = _load_active_geofences(db)
    wildlife = get_wildlife_summary(db, limit=30)
    alerts = gcs_alerts_engine.evaluate(
        telemetry=telem,
        battery=battery,
        safety=safety_guard.config,
        geofence_polygons=geofences,
        recent_wildlife_count=wildlife["total_wildlife_detections"],
    )
    latest_mission = db.query(GCSMission).order_by(GCSMission.id.desc()).first()
    return {
        "telemetry": telem,
        "battery": battery,
        "safety": safety_guard.config.to_dict(),
        "alerts": alerts,
        "mission_summary": serialize_mission(latest_mission) if latest_mission else None,
        "wildlife_recent_count": wildlife["total_wildlife_detections"],
    }


@router.get("/gcs/state", summary="Combined GCS UAV telemetry, 4S2P BMS, safety status, and alerts")
def get_gcs_state(
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    _ensure_flight_log(
        db,
        mode="SIMULATION" if mavlink_manager.is_simulated else "HARDWARE",
        uri=mavlink_manager.uri,
    )
    return _build_state_snapshot(db)


@router.post("/gcs/connect", summary="Connect GCS to MAVLink USB/UDP/TCP or Simulation")
def connect_gcs_link(
    body: GCSConnectSchema,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        res = mavlink_manager.connect(
            transport=body.transport,
            uri=body.uri,
            baud=body.baud,
            heartbeat_timeout_s=body.heartbeat_timeout_s,
        )
        _ensure_flight_log(db, mode=res["mode"], uri=res["uri"])
        return res
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/gcs/disconnect", summary="Disconnect active GCS telemetry link")
def disconnect_gcs_link(_admin: Principal = Depends(require_admin)):
    return mavlink_manager.disconnect()


@router.get("/gcs/safety", summary="Get GCS safety & hardware-control interlock settings")
def get_gcs_safety(_principal: Principal = Depends(require_viewer)):
    return {
        "safety": safety_guard.config.to_dict(),
        "mode": "SIMULATION" if mavlink_manager.is_simulated else "HARDWARE",
    }


@router.put("/gcs/safety", summary="Update GCS safety & operator hardware-control lock (admin)")
def update_gcs_safety(
    body: GCSSafetyConfigSchema,
    _admin: Principal = Depends(require_admin),
):
    updated = safety_guard.update_config(body.model_dump(exclude_none=True))
    return {"status": "updated", "safety": updated}


@router.post("/gcs/command", summary="Execute validated UAV command with safety interlocks")
def execute_gcs_command(
    body: GCSCommandSchema,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    telem = mavlink_manager.get_telemetry()
    gps = telem.get("gps") or {}
    home = telem.get("home") or {}
    geofences = _load_active_geofences(db)

    allowed, reason, target = safety_guard.validate_command(
        command=body.command,
        confirmed=body.confirmed,
        telemetry_connected=bool(telem.get("connected")),
        is_simulated=bool(telem.get("simulated", True)),
        allow_simulation_execution=body.allow_simulation_execution,
        altitude_m=body.altitude_m,
        flight_mode=body.flight_mode,
        drone_lat=float(gps.get("lat") or 0.0),
        drone_lon=float(gps.get("lon") or 0.0),
        home_lat=float(home.get("lat") or 0.0),
        home_lon=float(home.get("lon") or 0.0),
        geofence_polygons=geofences,
    )

    if not allowed:
        db.add(
            GCSCommandAudit(
                command=body.command,
                params_json=json.dumps(body.model_dump()),
                operator=admin.username,
                execution_mode="SIMULATION" if mavlink_manager.is_simulated else "HARDWARE",
                accepted=False,
                ack_message=reason,
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    try:
        ack_msg = mavlink_manager.send_command(
            body.command,
            altitude_m=body.altitude_m,
            flight_mode=body.flight_mode,
        )
        db.add(
            GCSCommandAudit(
                command=body.command,
                params_json=json.dumps(body.model_dump()),
                operator=admin.username,
                execution_mode=target,
                accepted=True,
                ack_message=ack_msg,
            )
        )
        db.commit()
        return {
            "accepted": True,
            "command": body.command,
            "execution_mode": target,
            "real_hardware_commanded": target == "HARDWARE",
            "ack_message": ack_msg,
        }
    except Exception as exc:
        db.add(
            GCSCommandAudit(
                command=body.command,
                params_json=json.dumps(body.model_dump()),
                operator=admin.username,
                execution_mode=target,
                accepted=False,
                ack_message=str(exc),
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get("/gcs/missions", summary="List planned & uploaded GCS missions")
def list_gcs_missions(
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    items = db.query(GCSMission).order_by(GCSMission.id.desc()).limit(30).all()
    return {"count": len(items), "missions": [serialize_mission(m) for m in items]}


@router.post("/gcs/mission/upload", summary="Validate & upload waypoint mission to flight controller or simulator")
def upload_gcs_mission(
    body: MissionUploadSchema,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    telem = mavlink_manager.get_telemetry()
    home = telem.get("home") or {}
    home_lat = float(home.get("lat") or 20.7804738)
    home_lon = float(home.get("lon") or 76.6780264)
    geofences = _load_active_geofences(db)
    wps = [w.model_dump() for w in body.waypoints]

    ok, reason = safety_guard.validate_waypoints(wps, home_lat, home_lon, geofences)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    try:
        upload_msg = mavlink_manager.upload_mission_mavlink(wps)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    mission = save_mission(
        db,
        name=body.name,
        waypoints=wps,
        rtl_on_complete=body.rtl_on_complete,
        default_alt_m=body.default_alt_m,
        default_speed_mps=body.default_speed_mps,
        is_simulated=mavlink_manager.is_simulated,
        home_lat=home_lat,
        home_lon=home_lon,
        status="uploaded",
    )
    return {
        "status": "uploaded",
        "mode": "SIMULATION" if mavlink_manager.is_simulated else "HARDWARE",
        "message": upload_msg,
        "mission": serialize_mission(mission),
    }


@router.post("/gcs/mission/{mission_id}/start", summary="Start uploaded GCS mission")
def start_gcs_mission(
    mission_id: int,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    mission = db.query(GCSMission).filter(GCSMission.id == mission_id).first()
    if not mission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
    wps = [
        {"lat": w.lat, "lon": w.lon, "alt_m": w.alt_m, "speed_mps": w.speed_mps, "action": w.action, "hold_seconds": w.hold_seconds}
        for w in mission.waypoints
    ]
    mavlink_manager.upload_mission_mavlink(wps)
    ack = mavlink_manager.send_command("MISSION_START")
    mission.status = "active"
    db.add(GCSCommandAudit(command="MISSION_START", params_json=json.dumps({"mission_id": mission_id}), operator=admin.username, execution_mode="SIMULATION" if mavlink_manager.is_simulated else "HARDWARE", accepted=True, ack_message=ack))
    db.commit()
    return {"status": "started", "ack_message": ack, "mission": serialize_mission(mission)}


@router.post("/gcs/mission/{mission_id}/pause", summary="Pause active GCS mission")
def pause_gcs_mission(
    mission_id: int,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    mission = db.query(GCSMission).filter(GCSMission.id == mission_id).first()
    if not mission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
    ack = mavlink_manager.send_command("MISSION_PAUSE")
    mission.status = "paused"
    db.add(GCSCommandAudit(command="MISSION_PAUSE", params_json=json.dumps({"mission_id": mission_id}), operator=admin.username, execution_mode="SIMULATION" if mavlink_manager.is_simulated else "HARDWARE", accepted=True, ack_message=ack))
    db.commit()
    return {"status": "paused", "ack_message": ack}


class GeoreferenceBody(BaseModel):
    bbox: List[float]
    image_width: int = 1280
    image_height: int = 720
    gimbal_pitch_deg: float = -45.0


@router.post("/gcs/georeference", summary="Project detection bbox onto ground GPS using live UAV pose")
def georeference_detection(
    body: GeoreferenceBody,
    _principal: Principal = Depends(require_viewer),
):
    from detection.georeference import project_bbox_to_ground_gps

    telem = mavlink_manager.get_telemetry()
    gps = telem.get("gps") or {}
    att = telem.get("attitude") or {}
    uav_lat = float(gps.get("lat") or 20.7804738)
    uav_lon = float(gps.get("lon") or 76.6780264)
    alt = float(telem.get("relative_alt_m") or 50.0)
    proj = project_bbox_to_ground_gps(
        bbox=body.bbox,
        image_width=body.image_width,
        image_height=body.image_height,
        uav_lat=uav_lat,
        uav_lon=uav_lon,
        rel_alt_m=alt,
        heading_deg=float(telem.get("heading_deg") or 0.0),
        roll_deg=float(att.get("roll_deg") or 0.0),
        pitch_deg=float(att.get("pitch_deg") or 0.0),
        gimbal_pitch_deg=body.gimbal_pitch_deg,
    )
    return {"uav_gps": {"lat": uav_lat, "lon": uav_lon, "alt_m": alt}, "ground_gps": proj}


@router.get("/gcs/wildlife", summary="Wildlife-only detection analytics, locations, and tracking for GCS")
def get_gcs_wildlife(
    limit: int = Query(100, ge=1, le=500),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    return get_wildlife_summary(db, limit=limit)


@router.post("/gcs/wildlife/simulate", summary="Create simulated wildlife detection at current simulated drone GPS")
def trigger_simulated_wildlife(
    body: SimWildlifeTriggerSchema,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not mavlink_manager.is_simulated:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Simulated wildlife detections can only be generated in SIMULATION mode.")
    telem = mavlink_manager.get_telemetry()
    gps = telem.get("gps") or {}
    try:
        created = record_simulated_wildlife_detection(
            db,
            species=body.species,
            confidence=body.confidence,
            count=body.count,
            lat=float(gps.get("lat") or 20.7804738),
            lon=float(gps.get("lon") or 76.6780264),
            alt=float(telem.get("relative_alt_m") or 50.0),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"status": "created", "simulated": True, "detections": created}


@router.post("/gcs/simulator/fault", summary="Inject or clear simulated UAV telemetry/BMS fault")
def set_simulator_fault(
    body: SimFaultSchema,
    _admin: Principal = Depends(require_admin),
):
    if not mavlink_manager.is_simulated:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Fault simulation is only permitted in SIMULATION mode.")
    mavlink_manager.simulator.inject_fault(body.fault)
    return {"status": "updated", "simulated": True, "active_fault": body.fault}


@router.get("/gcs/logs", summary="Flight logs and operator command audit history")
def get_gcs_logs(
    limit: int = Query(50, ge=1, le=300),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    flights = db.query(GCSFlightLog).order_by(GCSFlightLog.started_at.desc()).limit(limit).all()
    audits = db.query(GCSCommandAudit).order_by(GCSCommandAudit.timestamp.desc()).limit(limit).all()
    return {
        "flights": [
            {
                "id": f.id,
                "flight_uid": f.flight_uid,
                "mode": f.mode,
                "connection_uri": f.connection_uri,
                "started_at": f.started_at.isoformat() if f.started_at else None,
                "duration_s": f.duration_s,
                "max_altitude_m": f.max_altitude_m,
                "wildlife_detections": f.wildlife_detections,
            }
            for f in flights
        ],
        "commands": [
            {
                "id": a.id,
                "command": a.command,
                "operator": a.operator,
                "execution_mode": a.execution_mode,
                "accepted": a.accepted,
                "ack_message": a.ack_message,
                "timestamp": a.timestamp.isoformat() if a.timestamp else None,
            }
            for a in audits
        ],
    }


class ROS2ConnectBody(BaseModel):
    host: Optional[str] = "127.0.0.1"
    port: Optional[int] = 9090


@router.get("/gcs/ros2/status", summary="ROS 2 workspace, rosbridge status, and package list")
def get_ros2_status(_principal: Principal = Depends(require_viewer)):
    return ros2_bridge.get_status()


@router.post("/gcs/ros2/connect", summary="Connect FastAPI GCS to ROS 2 rosbridge_websocket")
def connect_ros2_bridge(
    body: ROS2ConnectBody,
    _admin: Principal = Depends(require_admin),
):
    try:
        return ros2_bridge.connect(host=body.host, port=body.port)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/gcs/ros2/disconnect", summary="Disconnect ROS 2 rosbridge connection")
def disconnect_ros2_bridge(_admin: Principal = Depends(require_admin)):
    return ros2_bridge.disconnect()


@router.get("/gcs/ros2/diagnostics", summary="ROS 2 node liveness, topic rates, TF2 frames, and ENU telemetry")
def get_ros2_diagnostics(_principal: Principal = Depends(require_viewer)):
    telem = mavlink_manager.get_telemetry()
    battery = build_gcs_battery_snapshot(telem)
    return ros2_bridge.get_diagnostics_snapshot(telem, battery)


@router.websocket("/ws/gcs")
async def ws_gcs_stream(websocket: WebSocket):
    if not await verify_ws_api_key(websocket):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        while True:
            with session_scope() as db:
                payload = _build_state_snapshot(db)
            await websocket.send_json(payload)
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        return
    except Exception:
        return
