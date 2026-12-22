"""
Live Surveillance and WebSocket API Router.
Provides GET /live and WebSockets /ws/live, /ws/detections, and /ws/telemetry.
"""

import asyncio
import time
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from database.database import get_db
from database.crud import get_dashboard_counts, list_alerts
from api.dependencies import verify_api_key, verify_ws_api_key
from api.websocket import ws_manager, detection_ws_manager, telemetry_ws_manager
from integrations.bms import bms_manager
from utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="", tags=["Live"])


@router.get("/live", dependencies=[Depends(verify_api_key)])
def get_live_status(db: Session = Depends(get_db)):
    """Returns real-time surveillance metrics: active cameras, recent alerts, and tracking counts."""
    counts = get_dashboard_counts(db)
    recent_alerts = list_alerts(db, unacknowledged_only=True, limit=10)

    return {
        "status": "online",
        "active_cameras": counts.get("total_cameras", 0),
        "total_tracked_animals": counts.get("total_animals", 0),
        "total_detections": counts.get("total_detections", 0),
        "active_alerts": counts.get("active_alerts", 0),
        "critical_alerts": counts.get("critical_alerts", 0),
        "recent_alerts": [
            {
                "id": a.id,
                "type": a.alert_type.value if hasattr(a.alert_type, "value") else str(a.alert_type),
                "severity": a.severity.value if hasattr(a.severity, "value") else str(a.severity),
                "message": a.message,
                "camera_id": a.camera_id,
                "time": a.timestamp.isoformat(),
            }
            for a in recent_alerts
        ],
        "timestamp": time.time(),
    }


@router.websocket("/ws/live")
async def websocket_live_endpoint(websocket: WebSocket):
    if not await verify_ws_api_key(websocket):
        return
    await ws_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_json({"type": "heartbeat", "client_msg": data, "server_time": time.time()})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception as e:
        logger.warning(f"WS /ws/live error: {e}")
        ws_manager.disconnect(websocket)


@router.websocket("/ws/detections")
async def websocket_detections_endpoint(websocket: WebSocket):
    """Broadcasts real-time detection events from /detect and live camera inference."""
    if not await verify_ws_api_key(websocket):
        return
    await detection_ws_manager.connect(websocket)
    try:
        await websocket.send_json({"type": "connected", "channel": "detections", "timestamp": time.time()})
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong", "timestamp": time.time()})
    except WebSocketDisconnect:
        detection_ws_manager.disconnect(websocket)
    except Exception as e:
        logger.warning(f"WS /ws/detections error: {e}")
        detection_ws_manager.disconnect(websocket)


@router.websocket("/ws/telemetry")
async def websocket_telemetry_endpoint(websocket: WebSocket):
    """Streams live ESP32-S3 BMS + Drone GPS telemetry every second."""
    if not await verify_ws_api_key(websocket):
        return
    await telemetry_ws_manager.connect(websocket)
    try:
        while True:
            snapshot = bms_manager.get_snapshot()
            await websocket.send_json(snapshot)
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        telemetry_ws_manager.disconnect(websocket)
    except Exception as e:
        logger.warning(f"WS /ws/telemetry error: {e}")
        telemetry_ws_manager.disconnect(websocket)
