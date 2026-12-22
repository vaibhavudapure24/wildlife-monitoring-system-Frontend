"""
Deterministic & Realistic UAV Flight Simulator for GCS Development and Testing.

All outputs are explicitly labeled `mode="SIMULATION"` and `simulated=True`.
Supports simulating:
- Patrol orbit or waypoint progression
- Arm/Disarm, Takeoff, Land, RTL, Hold, Mode switch, Emergency Stop
- GPS fix / satellite count, roll/pitch/yaw, compass heading, ground & vertical speed
- 4S2P battery discharge curve and fault injection (low/critical battery, GPS loss, link loss, high temp, geofence breach)
"""

from __future__ import annotations

import math
import threading
import time
from typing import Any, Dict, List, Optional

from .safety_guard import haversine_m

DEFAULT_HOME_LAT = 20.7804738
DEFAULT_HOME_LON = 76.6780264


class DroneSimulator:
    """Thread-safe UAV state simulator cleanly separated from real MAVLink hardware."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.connected: bool = True
        self.armed: bool = True
        self.flight_mode: str = "AUTO"
        self.flight_status: str = "AIRBORNE_PATROL"
        self.home_lat: float = DEFAULT_HOME_LAT
        self.home_lon: float = DEFAULT_HOME_LON
        self.lat: float = DEFAULT_HOME_LAT + 0.0008
        self.lon: float = DEFAULT_HOME_LON + 0.0005
        self.altitude_m: float = 68.0
        self.relative_alt_m: float = 68.0
        self.ground_speed_mps: float = 8.4
        self.vertical_speed_mps: float = 0.0
        self.heading_deg: float = 42.0
        self.roll_deg: float = 1.8
        self.pitch_deg: float = -2.1
        self.yaw_deg: float = 42.0
        self.gps_satellites: int = 16
        self.gps_fix_type: int = 3
        self.flight_start_ts: float = time.time() - 142.0
        self.last_heartbeat_ts: float = time.time()
        self.path_history: List[Dict[str, float]] = []

        # 4S2P Li-ion simulated pack state (14.4V nominal / 16.8V max, 10Ah, 144Wh)
        self.soc_pct: float = 86.0
        self.current_a: float = 13.4
        self.temperature_c: float = 34.2
        self.charging: bool = False
        self.active_fault: Optional[str] = None

        # Active simulated mission
        self.mission_waypoints: List[Dict[str, Any]] = []
        self.mission_active: bool = False
        self.mission_paused: bool = False
        self.mission_wp_index: int = 0
        self._angle_rad: float = 0.0
        self._last_step_ts: float = time.time()

    def set_connected(self, connected: bool) -> None:
        with self._lock:
            self.connected = connected
            if connected:
                self.last_heartbeat_ts = time.time()

    def inject_fault(self, fault: Optional[str]) -> None:
        with self._lock:
            self.active_fault = fault
            if fault == "link_loss":
                self.connected = False
            elif fault is None:
                self.connected = True
                self.last_heartbeat_ts = time.time()

    def set_mission(self, waypoints: List[Dict[str, Any]]) -> None:
        with self._lock:
            self.mission_waypoints = [dict(wp) for wp in waypoints]
            self.mission_wp_index = 0
            self.mission_active = False
            self.mission_paused = False

    def apply_command(
        self,
        command: str,
        *,
        altitude_m: Optional[float] = None,
        flight_mode: Optional[str] = None,
    ) -> str:
        with self._lock:
            self.last_heartbeat_ts = time.time()
            if command == "ARM":
                self.armed = True
                self.flight_status = "ARMED_READY"
                return "SIMULATION: Vehicle armed."
            if command == "DISARM":
                self.armed = False
                self.ground_speed_mps = 0.0
                self.vertical_speed_mps = 0.0
                self.relative_alt_m = 0.0
                self.altitude_m = 0.0
                self.mission_active = False
                self.flight_status = "DISARMED"
                return "SIMULATION: Vehicle disarmed."
            if command == "TAKEOFF":
                target = float(altitude_m or 35.0)
                self.armed = True
                self.flight_mode = "GUIDED"
                self.relative_alt_m = target
                self.altitude_m = target
                self.vertical_speed_mps = 1.6
                self.flight_status = "TAKING_OFF"
                return f"SIMULATION: Taking off to {target:.1f}m."
            if command == "LAND":
                self.flight_mode = "LAND"
                self.mission_active = False
                self.relative_alt_m = 0.0
                self.altitude_m = 0.0
                self.ground_speed_mps = 0.0
                self.vertical_speed_mps = -1.2
                self.armed = False
                self.flight_status = "LANDED"
                return "SIMULATION: Landed at current coordinates."
            if command == "RTL":
                self.flight_mode = "RTL"
                self.mission_active = False
                self.lat = self.home_lat + 0.0001
                self.lon = self.home_lon + 0.0001
                self.flight_status = "RETURNING_TO_HOME"
                return "SIMULATION: Returning to Home Launch."
            if command == "HOLD":
                self.flight_mode = "LOITER"
                self.mission_paused = True
                self.ground_speed_mps = 0.0
                self.vertical_speed_mps = 0.0
                self.flight_status = "POSITION_HOLD"
                return "SIMULATION: Holding GPS position."
            if command == "SET_MODE":
                self.flight_mode = (flight_mode or "GUIDED").upper()
                return f"SIMULATION: Flight mode switched to {self.flight_mode}."
            if command == "EMERGENCY_STOP":
                self.armed = False
                self.mission_active = False
                self.ground_speed_mps = 0.0
                self.vertical_speed_mps = 0.0
                self.flight_mode = "STABILIZE"
                self.flight_status = "EMERGENCY_STOPPED"
                return "SIMULATION: Emergency stop engaged."
            if command == "MISSION_START":
                if not self.mission_waypoints:
                    return "SIMULATION: No mission waypoints uploaded; resuming patrol orbit."
                self.armed = True
                self.flight_mode = "AUTO"
                self.mission_active = True
                self.mission_paused = False
                self.flight_status = "MISSION_ACTIVE"
                return f"SIMULATION: Executing mission ({len(self.mission_waypoints)} waypoints)."
            if command == "MISSION_PAUSE":
                self.mission_paused = True
                self.flight_mode = "LOITER"
                self.ground_speed_mps = 0.0
                self.flight_status = "MISSION_PAUSED"
                return "SIMULATION: Mission paused."
            return f"SIMULATION: Processed {command}."

    def step(self) -> Dict[str, Any]:
        with self._lock:
            now = time.time()
            dt_sec = max(0.05, min(5.0, now - self._last_step_ts))
            self._last_step_ts = now

            if self.connected and self.active_fault != "link_loss":
                self.last_heartbeat_ts = now

            if self.armed and self.connected:
                if self.mission_active and not self.mission_paused and self.mission_waypoints:
                    wp = self.mission_waypoints[self.mission_wp_index % len(self.mission_waypoints)]
                    target_lat = float(wp["lat"])
                    target_lon = float(wp["lon"])
                    target_alt = float(wp.get("alt_m", 50.0))
                    speed = float(wp.get("speed_mps", 8.0))
                    dlat = target_lat - self.lat
                    dlon = target_lon - self.lon
                    dist = haversine_m(self.lat, self.lon, target_lat, target_lon)
                    if dist < 12.0:
                        if self.mission_wp_index + 1 < len(self.mission_waypoints):
                            self.mission_wp_index += 1
                        else:
                            self.mission_active = False
                            self.flight_status = "MISSION_COMPLETED"
                    else:
                        step_frac = min(1.0, (speed * dt_sec) / max(dist, 1.0))
                        self.lat += dlat * step_frac
                        self.lon += dlon * step_frac
                        self.heading_deg = (math.degrees(math.atan2(dlon, dlat)) + 360.0) % 360.0
                    self.altitude_m += (target_alt - self.altitude_m) * 0.25
                    self.relative_alt_m = self.altitude_m
                    self.ground_speed_mps = speed
                    self.vertical_speed_mps = round(0.15 * math.sin(now * 0.7), 2)
                elif self.flight_mode not in {"LOITER", "LAND"} and self.relative_alt_m > 1.0:
                    self._angle_rad = (self._angle_rad + 0.045 * dt_sec) % (2.0 * math.pi)
                    radius_deg = 0.0014
                    if self.active_fault == "geofence_breach":
                        radius_deg = 0.018
                    self.lat = self.home_lat + radius_deg * math.sin(self._angle_rad)
                    self.lon = self.home_lon + radius_deg * math.cos(self._angle_rad)
                    self.heading_deg = (math.degrees(self._angle_rad) + 90.0) % 360.0
                    self.ground_speed_mps = 8.6 + 0.6 * math.sin(now * 0.5)
                    self.vertical_speed_mps = 0.2 * math.cos(now * 0.8)
                    self.roll_deg = 4.2 * math.sin(now * 0.6)
                    self.pitch_deg = -1.8 + 0.9 * math.cos(now * 0.7)
                    self.yaw_deg = self.heading_deg

                # Slow battery discharge during active flight
                self.current_a = 13.8 if self.relative_alt_m > 1.0 else 2.2
                self.soc_pct = max(5.0, self.soc_pct - (self.current_a * dt_sec / 3600.0) * 10.0)
                self.temperature_c = min(62.0, 33.5 + 0.04 * (100.0 - self.soc_pct) + 1.2 * math.sin(now * 0.2))
            else:
                self.ground_speed_mps = 0.0
                self.vertical_speed_mps = 0.0
                self.roll_deg = 0.0
                self.pitch_deg = 0.0
                self.current_a = 0.8

            # Apply fault overrides cleanly for testing
            eff_soc = self.soc_pct
            eff_temp = self.temperature_c
            eff_sats = self.gps_satellites
            eff_fix = self.gps_fix_type
            if self.active_fault == "low_battery":
                eff_soc = 24.0
            elif self.active_fault == "critical_battery":
                eff_soc = 11.5
            elif self.active_fault == "gps_loss":
                eff_sats = 2
                eff_fix = 0
            elif self.active_fault == "high_temp":
                eff_temp = 61.5

            # Append path breadcrumb
            if not self.path_history or (
                abs(self.path_history[-1]["lat"] - self.lat) > 0.00003
                or abs(self.path_history[-1]["lon"] - self.lon) > 0.00003
            ):
                self.path_history = (self.path_history[-299:] + [{"lat": round(self.lat, 7), "lon": round(self.lon, 7), "alt_m": round(self.relative_alt_m, 1)}])

            # 4S2P 14.4V nominal / 16.8V max voltage mapping
            pack_v = round(12.0 + 4.8 * (eff_soc / 100.0), 3)
            cell_v = round(pack_v / 4.0, 3)
            cells_v = [round(cell_v + delta, 3) for delta in (0.004, -0.003, 0.002, -0.003)]
            dist_home = haversine_m(self.home_lat, self.home_lon, self.lat, self.lon)
            heartbeat_age = max(0.0, now - self.last_heartbeat_ts)

            return {
                "mode": "SIMULATION",
                "simulated": True,
                "connected": self.connected,
                "telemetry_status": "SIMULATION_CONNECTED" if self.connected else "LINK_LOST",
                "transport": "simulation",
                "uri": "sim://local-uav",
                "heartbeat_age_s": round(heartbeat_age, 2),
                "armed": self.armed,
                "flight_mode": self.flight_mode,
                "flight_status": self.flight_status,
                "flight_duration_s": round(now - self.flight_start_ts, 1) if self.armed else 0.0,
                "gps": {
                    "lat": round(self.lat, 7),
                    "lon": round(self.lon, 7),
                    "satellites": eff_sats,
                    "fix_type": eff_fix,
                    "fix_label": "3D_FIX" if eff_fix >= 3 else ("2D_FIX" if eff_fix == 2 else "NO_FIX"),
                },
                "home": {
                    "lat": self.home_lat,
                    "lon": self.home_lon,
                },
                "distance_from_home_m": round(dist_home, 1),
                "altitude_m": round(self.altitude_m, 2),
                "relative_alt_m": round(self.relative_alt_m, 2),
                "ground_speed_mps": round(self.ground_speed_mps, 2),
                "vertical_speed_mps": round(self.vertical_speed_mps, 2),
                "heading_deg": round(self.heading_deg, 1),
                "attitude": {
                    "roll_deg": round(self.roll_deg, 2),
                    "pitch_deg": round(self.pitch_deg, 2),
                    "yaw_deg": round(self.yaw_deg, 1),
                },
                "mission": {
                    "active": self.mission_active,
                    "paused": self.mission_paused,
                    "waypoint_index": self.mission_wp_index,
                    "total_waypoints": len(self.mission_waypoints),
                },
                "path": self.path_history,
                "mavlink_battery": {
                    "voltage_v": pack_v,
                    "current_a": round(self.current_a, 2),
                    "soc_pct": round(eff_soc, 1),
                    "cells_v": cells_v,
                    "temperature_c": round(eff_temp, 1),
                    "charging": self.charging,
                },
                "active_fault": self.active_fault,
                "timestamp": now,
            }
