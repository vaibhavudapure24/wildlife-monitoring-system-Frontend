"""
WebSocket managers for live real-time detections and BMS/Drone telemetry streaming.
"""

from typing import List, Dict, Any
from fastapi import WebSocket
from utils.logger import get_logger

logger = get_logger(__name__)


class ConnectionManager:
    """Manages active WebSocket client connections and broadcasts live JSON updates."""

    def __init__(self, channel_name: str = "live"):
        self.channel_name = channel_name
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"WS[{self.channel_name}] client connected. Active: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            logger.info(f"WS[{self.channel_name}] client disconnected. Active: {len(self.active_connections)}")

    async def broadcast(self, message: Dict[str, Any]):
        dead_connections = []
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                dead_connections.append(connection)

        for dead in dead_connections:
            self.disconnect(dead)


ws_manager = ConnectionManager("live")
detection_ws_manager = ConnectionManager("detections")
telemetry_ws_manager = ConnectionManager("telemetry")
