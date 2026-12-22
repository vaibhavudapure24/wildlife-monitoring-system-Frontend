"""
Real-time GCS Alerts Evaluator.

Evaluates telemetry, BMS, geofence, GPS, mission completion, and wildlife detections
to generate structured visual + audible notifications without crashing pipelines.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List

from .safety_guard import SafetyConfig, point_in_polygon


class GCSAlertsEngine:
    """Evaluates live UAV + BMS state into active structured GCS alerts."""

    def __init__(self) -> None:
        self._last_mission_alert_ts: float = 0.0

    def evaluate(
        self,
        *,
        telemetry: Dict[str, Any],
        battery: Dict[str, Any],
        safety: SafetyConfig,
        geofence_polygons: List[List[List[float]]],
        recent_wildlife_count: int = 0,
    ) -> List[Dict[str, Any]]:
        now = time.time()
        alerts: List[Dict[str, Any]] = []
        sim = bool(telemetry.get("simulated", True))

        def add_alert(code: str, severity: str, title: str, message: str, sound: bool = False) -> None:
            alerts.append({
                "code": code,
                "severity": severity,  # info | warning | critical
                "title": title,
                "message": message,
                "audible": sound and safety.audio_alerts_enabled,
                "simulated": sim,
                "timestamp": now,
            })

        if not telemetry.get("connected"):
            add_alert(
                "LINK_LOSS",
                "critical",
                "Telemetry Link Lost / Drone Disconnected",
                f"No MAVLink heartbeat on {telemetry.get('uri', 'unknown')}. Flight commands locked.",
                sound=True,
            )

        gps = telemetry.get("gps") or {}
        if telemetry.get("connected") and (gps.get("fix_type", 0) < 2 or gps.get("satellites", 0) < 5):
            add_alert(
                "GPS_SIGNAL_LOSS",
                "critical",
                "GPS Signal Loss",
                f"Degraded GPS fix ({gps.get('fix_label', 'NO_FIX')}, {gps.get('satellites', 0)} satellites).",
                sound=True,
            )

        soc = battery.get("percentage")
        if soc is not None:
            if float(soc) <= safety.critical_battery_pct:
                add_alert(
                    "CRITICAL_BATTERY",
                    "critical",
                    "Critical Battery Level",
                    f"4S2P pack at {soc:.1f}% ({battery.get('voltage_v')}V). Immediate RTL/Land required.",
                    sound=True,
                )
            elif float(soc) <= safety.low_battery_pct:
                add_alert(
                    "LOW_BATTERY",
                    "warning",
                    "Low Battery Warning",
                    f"4S2P pack at {soc:.1f}% ({battery.get('voltage_v')}V). Plan Return-To-Launch.",
                    sound=True,
                )

        temp_c = battery.get("temperature_c")
        if temp_c is not None and float(temp_c) >= safety.high_temp_c:
            add_alert(
                "HIGH_TEMPERATURE",
                "critical",
                "High Battery Temperature",
                f"Battery temperature reached {temp_c:.1f}°C (limit {safety.high_temp_c:.0f}°C).",
                sound=True,
            )

        lat, lon = gps.get("lat"), gps.get("lon")
        if safety.enforce_geofence and lat is not None and lon is not None and geofence_polygons:
            for poly in geofence_polygons:
                if len(poly) >= 3 and not point_in_polygon(float(lat), float(lon), poly):
                    add_alert(
                        "GEOFENCE_VIOLATION",
                        "critical",
                        "Geofence Boundary Violation",
                        f"UAV ({lat:.5f}, {lon:.5f}) exited active geofence zone.",
                        sound=True,
                    )
                    break

        if telemetry.get("flight_status") == "MISSION_COMPLETED":
            add_alert(
                "MISSION_COMPLETED",
                "info",
                "Mission Completed",
                "All uploaded mission waypoints reached.",
                sound=False,
            )

        if telemetry.get("error"):
            add_alert(
                "FC_WARNING",
                "warning",
                "Flight Controller Warning",
                str(telemetry["error"]),
                sound=False,
            )

        if recent_wildlife_count > 0:
            add_alert(
                "WILDLIFE_DETECTED",
                "info",
                "Wildlife Detection Active",
                f"{recent_wildlife_count} wildlife detection(s) logged in mission window.",
                sound=False,
            )

        return alerts


gcs_alerts_engine = GCSAlertsEngine()
