"""
ROS 2 Diagnostics Context Provider for DroneAI Assistant.
Reads live status from ros2_bridge and never pretends ROS 2 nodes are running when offline.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any, Dict

_REPO_ROOT = Path(__file__).resolve().parents[3]
if (_REPO_ROOT / "GCS").is_dir() and str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def collect_ros_context() -> Dict[str, Any]:
    try:
        from GCS.backend.bms_adapter import build_gcs_battery_snapshot
        from GCS.backend.mavlink_client import mavlink_manager
        from GCS.backend.ros2_bridge import ros2_bridge

        telem = mavlink_manager.get_telemetry()
        batt = build_gcs_battery_snapshot(telem)
        status = ros2_bridge.get_status()
        diag = ros2_bridge.get_diagnostics_snapshot(telem, batt)
        return {
            "available": True,
            "rosbridge_connected": bool(diag.get("rosbridge_connected")),
            "rosbridge_uri": status.get("rosbridge_uri"),
            "distro": status.get("distro", "jazzy"),
            "fc_protocol": status.get("fc_protocol", "mavros2"),
            "status": diag.get("status"),
            "dds_ok": bool(diag.get("dds_ok")),
            "fc_connected": bool(diag.get("fc_connected")),
            "px4_connected": bool(mav_telemetry.get("connected")),
            "armed": bool(mav_telemetry.get("armed")),
            "flight_mode": mav_telemetry.get("flight_mode"),
            "flight_status": mav_telemetry.get("flight_status"),
            "vehicle_position": {
                "gps": mav_telemetry.get("gps"),
                "altitude_m": mav_telemetry.get("altitude_m"),
                "relative_alt_m": mav_telemetry.get("relative_alt_m"),
                "enu_frame": diag.get("enu_frame"),
            },
            "gps_ok": bool(diag.get("gps_ok")),
            "camera_ok": bool(diag.get("camera_ok")),
            "battery_ok": bool(diag.get("battery_ok")),
            "ai_inference_ok": bool(diag.get("ai_inference_ok")),
            "nodes": diag.get("nodes", []),
            "workspace_packages": status.get("workspace_packages", []),
            "topics": diag.get("topics", {}),
            "tf_frames": diag.get("tf_frames", []),
            "last_error": diag.get("last_error"),
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
    except Exception as exc:
        return {
            "available": False,
            "rosbridge_connected": False,
            "error": str(exc),
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
