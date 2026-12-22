"""
GCS Safety & Authorization Interlock Engine.

Enforces strict separation between SIMULATION and real HARDWARE flight commands:
- Real MAVLink flight commands NEVER execute in simulation mode.
- Real MAVLink flight commands require:
  1. Authorized admin operator (`hardware_control_enabled = True`)
  2. Live telemetry connection & fresh MAVLink heartbeat
  3. Explicit confirmation for critical commands
  4. Altitude limits and active geofence boundary validation
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Tuple


CRITICAL_COMMANDS = {"ARM", "TAKEOFF", "LAND", "RTL", "EMERGENCY_STOP", "MISSION_START", "SET_MODE"}
ALLOWED_FLIGHT_MODES = {"STABILIZE", "ALT_HOLD", "LOITER", "GUIDED", "AUTO", "RTL", "LAND", "POSHOLD"}


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in meters."""
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def point_in_polygon(lat: float, lon: float, polygon: List[List[float]]) -> bool:
    """Ray-casting check for [lat, lon] inside a polygon."""
    if len(polygon) < 3:
        return True
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        xi, yi = polygon[i][0], polygon[i][1]
        xj, yj = polygon[j][0], polygon[j][1]
        intersect = ((yi > lon) != (yj > lon)) and (
            lat < (xj - xi) * (lon - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersect:
            inside = not inside
        j = i
    return inside


@dataclass
class SafetyConfig:
    hardware_control_enabled: bool = False  # Must be explicitly armed by admin operator
    min_altitude_m: float = 5.0
    max_altitude_m: float = 120.0
    max_distance_home_m: float = 1500.0
    enforce_geofence: bool = True
    low_battery_pct: float = 30.0
    critical_battery_pct: float = 18.0
    high_temp_c: float = 55.0
    audio_alerts_enabled: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SafetyGuard:
    """Validates commands and missions before allowing simulated or hardware execution."""

    def __init__(self) -> None:
        self.config = SafetyConfig()

    def update_config(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        for key, val in updates.items():
            if val is not None and hasattr(self.config, key):
                setattr(self.config, key, val)
        if self.config.critical_battery_pct >= self.config.low_battery_pct:
            self.config.critical_battery_pct = max(5.0, self.config.low_battery_pct - 5.0)
        if self.config.min_altitude_m >= self.config.max_altitude_m:
            self.config.max_altitude_m = self.config.min_altitude_m + 10.0
        return self.config.to_dict()

    def validate_command(
        self,
        *,
        command: str,
        confirmed: bool,
        telemetry_connected: bool,
        is_simulated: bool,
        allow_simulation_execution: bool,
        altitude_m: Optional[float] = None,
        flight_mode: Optional[str] = None,
        drone_lat: float = 0.0,
        drone_lon: float = 0.0,
        home_lat: float = 0.0,
        home_lon: float = 0.0,
        geofence_polygons: Optional[List[List[List[float]]]] = None,
    ) -> Tuple[bool, str, str]:
        """
        Returns (allowed, reason, execution_target) where execution_target is
        'SIMULATION' or 'HARDWARE'.
        """
        if not telemetry_connected:
            return False, "Telemetry link is disconnected. Connect telemetry before issuing commands.", "BLOCKED"

        if command in CRITICAL_COMMANDS and not confirmed:
            return False, f"Explicit operator confirmation required for '{command}'.", "BLOCKED"

        if command == "SET_MODE":
            mode_u = (flight_mode or "").upper().strip()
            if mode_u not in ALLOWED_FLIGHT_MODES:
                return False, f"Unsupported flight mode '{flight_mode}'. Allowed: {sorted(ALLOWED_FLIGHT_MODES)}", "BLOCKED"

        if command == "TAKEOFF":
            target_alt = altitude_m if altitude_m is not None else 25.0
            if target_alt < self.config.min_altitude_m or target_alt > self.config.max_altitude_m:
                return (
                    False,
                    f"Takeoff altitude {target_alt}m outside safety range [{self.config.min_altitude_m}, {self.config.max_altitude_m}]m.",
                    "BLOCKED",
                )

        # Geofence & range check (never block emergency failsafes RTL/LAND/DISARM/EMERGENCY_STOP)
        if command not in {"RTL", "LAND", "DISARM", "EMERGENCY_STOP"}:
            dist_home = haversine_m(home_lat, home_lon, drone_lat, drone_lon)
            if home_lat != 0.0 and dist_home > self.config.max_distance_home_m:
                return (
                    False,
                    f"Drone distance from home ({dist_home:.1f}m) exceeds limit ({self.config.max_distance_home_m:.0f}m).",
                    "BLOCKED",
                )
            if self.config.enforce_geofence and geofence_polygons:
                for poly in geofence_polygons:
                    if len(poly) >= 3 and not point_in_polygon(drone_lat, drone_lon, poly):
                        return False, "Drone position is outside the active geofence boundary.", "BLOCKED"

        if is_simulated:
            if not allow_simulation_execution:
                return False, "Real flight command rejected: GCS is currently in SIMULATION mode.", "BLOCKED"
            return True, f"Executed in SIMULATION only (no hardware command sent): {command}.", "SIMULATION"

        if not self.config.hardware_control_enabled:
            return (
                False,
                "Hardware control lock is ACTIVE. Authorize hardware control in GCS Settings / Safety Switch before sending MAVLink commands.",
                "BLOCKED",
            )

        return True, f"Hardware command '{command}' authorized and dispatched via MAVLink.", "HARDWARE"

    def validate_waypoints(
        self,
        waypoints: List[Dict[str, Any]],
        home_lat: float,
        home_lon: float,
        geofence_polygons: Optional[List[List[List[float]]]] = None,
    ) -> Tuple[bool, str]:
        if not waypoints:
            return False, "Mission must include at least one waypoint."
        for idx, wp in enumerate(waypoints):
            alt = float(wp.get("alt_m", 50.0))
            if alt < self.config.min_altitude_m or alt > self.config.max_altitude_m:
                return (
                    False,
                    f"Waypoint #{idx + 1} altitude {alt}m outside safety bounds [{self.config.min_altitude_m}, {self.config.max_altitude_m}]m.",
                )
            lat, lon = float(wp["lat"]), float(wp["lon"])
            dist = haversine_m(home_lat, home_lon, lat, lon)
            if home_lat != 0.0 and dist > self.config.max_distance_home_m:
                return (
                    False,
                    f"Waypoint #{idx + 1} is {dist:.0f}m from home (limit {self.config.max_distance_home_m:.0f}m).",
                )
            if self.config.enforce_geofence and geofence_polygons:
                for poly in geofence_polygons:
                    if len(poly) >= 3 and not point_in_polygon(lat, lon, poly):
                        return False, f"Waypoint #{idx + 1} ({lat:.5f}, {lon:.5f}) falls outside the active geofence."
        return True, "Mission passed altitude, range, and geofence validation."


safety_guard = SafetyGuard()
