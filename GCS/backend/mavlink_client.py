"""
MAVLink Telemetry & Command Client (USB/Serial, UDP, TCP + SIMULATION fallback).

Uses `pymavlink` when installed for real ArduPilot / PX4 / SITL connectivity.
Maintains strict separation between SIMULATION and real MAVLink hardware:
- Never sends MAVLink flight commands while in simulation mode.
- Does not fabricate hardware telemetry when hardware is disconnected.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from utils.logger import get_logger
from .safety_guard import haversine_m
from .simulator import DEFAULT_HOME_LAT, DEFAULT_HOME_LON, DroneSimulator

logger = get_logger(__name__)


def _pymavlink_available() -> bool:
    try:
        import pymavlink.mavutil  # type: ignore  # noqa: F401
        return True
    except Exception:
        return False


class MAVLinkClientManager:
    """Manages active MAVLink hardware link OR explicit DroneSimulator."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.simulator = DroneSimulator()
        self.transport: str = "simulation"  # simulation | udp | tcp | serial
        self.uri: str = "sim://local-uav"
        self.baud: int = 57600
        self.heartbeat_timeout_s: float = 5.0
        self._mav: Any = None
        self._rx_thread: Optional[threading.Thread] = None
        self._stop_rx = threading.Event()

        # Real MAVLink state (populated strictly from live MAVLink messages)
        self._hw_connected: bool = False
        self._hw_last_hb: Optional[float] = None
        self._hw_armed: bool = False
        self._hw_mode: str = "UNKNOWN"
        self._hw_status: str = "DISCONNECTED"
        self._hw_lat: Optional[float] = None
        self._hw_lon: Optional[float] = None
        self._hw_alt_m: Optional[float] = None
        self._hw_rel_alt_m: Optional[float] = None
        self._hw_sats: int = 0
        self._hw_fix: int = 0
        self._hw_gspeed: float = 0.0
        self._hw_vspeed: float = 0.0
        self._hw_heading: float = 0.0
        self._hw_roll: float = 0.0
        self._hw_pitch: float = 0.0
        self._hw_yaw: float = 0.0
        self._hw_home: Tuple[float, float] = (DEFAULT_HOME_LAT, DEFAULT_HOME_LON)
        self._hw_path: List[Dict[str, float]] = []
        self._hw_batt_v: Optional[float] = None
        self._hw_batt_a: Optional[float] = None
        self._hw_batt_soc: Optional[float] = None
        self._hw_batt_cells: Optional[List[float]] = None
        self._hw_batt_temp_c: Optional[float] = None
        self._hw_flight_start_ts: Optional[float] = None
        self._hw_error: Optional[str] = None
        self._hw_mission_wp_seq: int = 0
        self._hw_mission_total: int = 0

    @property
    def is_simulated(self) -> bool:
        return self.transport == "simulation"

    def connect(
        self,
        *,
        transport: str,
        uri: Optional[str] = None,
        baud: int = 57600,
        heartbeat_timeout_s: float = 5.0,
    ) -> Dict[str, Any]:
        self.disconnect(keep_simulation=False)
        self.transport = transport.lower()
        self.baud = baud
        self.heartbeat_timeout_s = heartbeat_timeout_s
        self._hw_error = None

        if self.transport == "simulation":
            self.uri = "sim://local-uav"
            self.simulator.set_connected(True)
            return {"status": "connected", "mode": "SIMULATION", "uri": self.uri, "pymavlink_installed": _pymavlink_available()}

        if not _pymavlink_available():
            self._hw_connected = False
            self._hw_error = "pymavlink package is not installed; hardware MAVLink link unavailable."
            raise RuntimeError(self._hw_error)

        from pymavlink import mavutil  # type: ignore

        resolved_uri = (uri or "").strip()
        if not resolved_uri:
            if self.transport == "udp":
                resolved_uri = "udpin:0.0.0.0:14550"
            elif self.transport == "tcp":
                resolved_uri = "tcp:127.0.0.1:5760"
            else:
                resolved_uri = "/dev/ttyACM0"
        elif self.transport == "udp" and resolved_uri.startswith("udp:"):
            resolved_uri = "udpin:" + resolved_uri[4:]

        self.uri = resolved_uri
        try:
            self._mav = mavutil.mavlink_connection(resolved_uri, baud=baud)
            hb = self._mav.wait_heartbeat(timeout=min(heartbeat_timeout_s, 4.0))
            if hb is None:
                self._hw_connected = False
                self._hw_error = f"Timed out waiting for MAVLink heartbeat on '{resolved_uri}'."
                raise TimeoutError(self._hw_error)
            self._hw_connected = True
            self._hw_last_hb = time.time()
            self._stop_rx.clear()
            self._rx_thread = threading.Thread(target=self._rx_loop, daemon=True, name="gcs-mavlink-rx")
            self._rx_thread.start()
            return {"status": "connected", "mode": "HARDWARE", "uri": self.uri, "system_id": self._mav.target_system}
        except Exception as exc:
            self._hw_connected = False
            self._hw_error = str(exc)
            if self._mav is not None:
                try:
                    self._mav.close()
                except Exception:
                    pass
                self._mav = None
            raise

    def disconnect(self, keep_simulation: bool = True) -> Dict[str, Any]:
        self._stop_rx.set()
        if self._rx_thread is not None and self._rx_thread.is_alive():
            self._rx_thread.join(timeout=1.5)
        self._rx_thread = None
        if self._mav is not None:
            try:
                self._mav.close()
            except Exception:
                pass
            self._mav = None
        self._hw_connected = False
        self._hw_status = "DISCONNECTED"
        if self.transport == "simulation" and not keep_simulation:
            self.simulator.set_connected(False)
        elif self.transport == "simulation":
            self.simulator.set_connected(False)
        return {"status": "disconnected", "transport": self.transport}

    def _rx_loop(self) -> None:
        from pymavlink import mavutil  # type: ignore

        while not self._stop_rx.is_set() and self._mav is not None:
            try:
                msg = self._mav.recv_match(blocking=True, timeout=0.5)
                if msg is None:
                    if self._hw_last_hb and (time.time() - self._hw_last_hb) > self.heartbeat_timeout_s:
                        self._hw_connected = False
                        self._hw_status = "HEARTBEAT_LOST"
                    continue

                mtype = msg.get_type()
                now = time.time()
                with self._lock:
                    if mtype == "HEARTBEAT":
                        self._hw_last_hb = now
                        self._hw_connected = True
                        self._hw_armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                        self._hw_mode = str(mavutil.mode_string_v10(msg))
                        self._hw_status = "ARMED" if self._hw_armed else "DISARMED"
                        if self._hw_armed and self._hw_flight_start_ts is None:
                            self._hw_flight_start_ts = now
                        elif not self._hw_armed:
                            self._hw_flight_start_ts = None
                    elif mtype == "GLOBAL_POSITION_INT":
                        self._hw_lat = msg.lat / 1e7
                        self._hw_lon = msg.lon / 1e7
                        self._hw_alt_m = msg.alt / 1000.0
                        self._hw_rel_alt_m = msg.relative_alt / 1000.0
                        self._hw_vspeed = -msg.vz / 100.0
                        if msg.hdg != 65535:
                            self._hw_heading = msg.hdg / 100.0
                        self._hw_path = (self._hw_path[-299:] + [{"lat": self._hw_lat, "lon": self._hw_lon, "alt_m": self._hw_rel_alt_m}])
                    elif mtype == "GPS_RAW_INT":
                        self._hw_fix = int(msg.fix_type)
                        self._hw_sats = int(msg.satellites_visible)
                    elif mtype == "ATTITUDE":
                        self._hw_roll = round(math.degrees(msg.roll), 2)
                        self._hw_pitch = round(math.degrees(msg.pitch), 2)
                        self._hw_yaw = round((math.degrees(msg.yaw) + 360.0) % 360.0, 1)
                    elif mtype == "VFR_HUD":
                        self._hw_gspeed = round(float(msg.groundspeed), 2)
                        self._hw_heading = round(float(msg.heading), 1)
                    elif mtype == "HOME_POSITION":
                        self._hw_home = (msg.latitude / 1e7, msg.longitude / 1e7)
                    elif mtype == "SYS_STATUS":
                        if msg.voltage_battery != 65535:
                            self._hw_batt_v = round(msg.voltage_battery / 1000.0, 3)
                        if msg.current_battery != -1:
                            self._hw_batt_a = round(msg.current_battery / 100.0, 2)
                        if msg.battery_remaining != -1:
                            self._hw_batt_soc = float(msg.battery_remaining)
                    elif mtype == "BATTERY_STATUS":
                        # Parse genuine cell voltages only when reported (!= 65535 UINT16_MAX)
                        valid_cells = [round(v / 1000.0, 3) for v in (msg.voltages or [])[:4] if 500 < v < 65535]
                        self._hw_batt_cells = valid_cells if valid_cells else None
                        if msg.temperature != 32767:  # INT16_MAX = invalid
                            self._hw_batt_temp_c = round(msg.temperature / 100.0, 1)
                    elif mtype == "MISSION_CURRENT":
                        self._hw_mission_wp_seq = int(msg.seq)
            except Exception as exc:
                logger.warning(f"MAVLink RX loop error: {exc}")

    def send_command(
        self,
        command: str,
        *,
        altitude_m: Optional[float] = None,
        flight_mode: Optional[str] = None,
    ) -> str:
        """Dispatches command to Simulator OR real MAVLink hardware (after SafetyGuard approved)."""
        if self.is_simulated:
            return self.simulator.apply_command(command, altitude_m=altitude_m, flight_mode=flight_mode)

        if self._mav is None or not self._hw_connected:
            raise RuntimeError("MAVLink connection is not active.")

        from pymavlink import mavutil  # type: ignore

        if command == "ARM":
            self._mav.arducopter_arm()
        elif command == "DISARM":
            self._mav.arducopter_disarm()
        elif command == "TAKEOFF":
            alt = float(altitude_m or 25.0)
            self._mav.mav.command_long_send(
                self._mav.target_system,
                self._mav.target_component,
                mavutil.mavlink.MAV_CMD_NAV_TAKEOFF,
                0, 0, 0, 0, 0, 0, 0, alt,
            )
        elif command == "LAND":
            self._mav.mav.command_long_send(
                self._mav.target_system,
                self._mav.target_component,
                mavutil.mavlink.MAV_CMD_NAV_LAND,
                0, 0, 0, 0, 0, 0, 0, 0,
            )
        elif command == "RTL":
            self._mav.set_mode_apm("RTL")
        elif command == "HOLD":
            self._mav.set_mode_apm("LOITER")
        elif command == "SET_MODE" and flight_mode:
            self._mav.set_mode_apm(flight_mode.upper())
        elif command == "EMERGENCY_STOP":
            self._mav.mav.command_long_send(
                self._mav.target_system,
                self._mav.target_component,
                mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
                0, 0, 21196, 0, 0, 0, 0, 0,
            )
        elif command == "MISSION_START":
            self._mav.set_mode_apm("AUTO")
        elif command == "MISSION_PAUSE":
            self._mav.set_mode_apm("LOITER")

        return f"MAVLink command '{command}' transmitted to system {self._mav.target_system}."

    def upload_mission_mavlink(self, waypoints: List[Dict[str, Any]]) -> str:
        if self.is_simulated:
            self.simulator.set_mission(waypoints)
            return f"SIMULATION: Loaded {len(waypoints)} waypoints into simulated flight controller."

        if self._mav is None or not self._hw_connected:
            raise RuntimeError("MAVLink hardware link disconnected; cannot upload mission.")

        from pymavlink import mavutil  # type: ignore

        self._mav.mav.mission_clear_all_send(self._mav.target_system, self._mav.target_component)
        self._mav.mav.mission_count_send(self._mav.target_system, self._mav.target_component, len(waypoints))
        for seq, wp in enumerate(waypoints):
            cmd_id = mavutil.mavlink.MAV_CMD_NAV_WAYPOINT
            if wp.get("action") == "TAKEOFF":
                cmd_id = mavutil.mavlink.MAV_CMD_NAV_TAKEOFF
            elif wp.get("action") == "RTL":
                cmd_id = mavutil.mavlink.MAV_CMD_NAV_RETURN_TO_LAUNCH
            elif wp.get("action") == "LAND":
                cmd_id = mavutil.mavlink.MAV_CMD_NAV_LAND
            elif wp.get("action") == "LOITER":
                cmd_id = mavutil.mavlink.MAV_CMD_NAV_LOITER_TIME

            self._mav.mav.mission_item_int_send(
                self._mav.target_system,
                self._mav.target_component,
                seq,
                mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
                cmd_id,
                0,
                1,
                float(wp.get("hold_seconds", 0.0)),
                2.0,
                0.0,
                0.0,
                int(float(wp["lat"]) * 1e7),
                int(float(wp["lon"]) * 1e7),
                float(wp.get("alt_m", 50.0)),
            )
        self._hw_mission_total = len(waypoints)
        return f"MAVLink: Uploaded {len(waypoints)} waypoints to flight controller."

    def get_telemetry(self) -> Dict[str, Any]:
        if self.is_simulated:
            return self.simulator.step()

        now = time.time()
        hb_age = round(now - self._hw_last_hb, 2) if self._hw_last_hb else None
        connected = self._hw_connected and hb_age is not None and hb_age <= self.heartbeat_timeout_s
        lat = self._hw_lat
        lon = self._hw_lon
        dist_home = (
            round(haversine_m(self._hw_home[0], self._hw_home[1], lat, lon), 1)
            if lat is not None and lon is not None
            else None
        )
        return {
            "mode": "HARDWARE",
            "simulated": False,
            "connected": connected,
            "telemetry_status": "MAVLINK_CONNECTED" if connected else "DISCONNECTED",
            "transport": self.transport,
            "uri": self.uri,
            "heartbeat_age_s": hb_age,
            "armed": self._hw_armed,
            "flight_mode": self._hw_mode,
            "flight_status": self._hw_status,
            "flight_duration_s": round(now - self._hw_flight_start_ts, 1) if self._hw_flight_start_ts else 0.0,
            "gps": {
                "lat": lat,
                "lon": lon,
                "satellites": self._hw_sats,
                "fix_type": self._hw_fix,
                "fix_label": "3D_FIX" if self._hw_fix >= 3 else ("2D_FIX" if self._hw_fix == 2 else "NO_FIX"),
            },
            "home": {"lat": self._hw_home[0], "lon": self._hw_home[1]},
            "distance_from_home_m": dist_home,
            "altitude_m": self._hw_alt_m,
            "relative_alt_m": self._hw_rel_alt_m,
            "ground_speed_mps": self._hw_gspeed,
            "vertical_speed_mps": self._hw_vspeed,
            "heading_deg": self._hw_heading,
            "attitude": {"roll_deg": self._hw_roll, "pitch_deg": self._hw_pitch, "yaw_deg": self._hw_yaw},
            "mission": {
                "active": self._hw_mode == "AUTO",
                "paused": False,
                "waypoint_index": self._hw_mission_wp_seq,
                "total_waypoints": self._hw_mission_total,
            },
            "path": self._hw_path,
            "mavlink_battery": {
                "voltage_v": self._hw_batt_v,
                "current_a": self._hw_batt_a,
                "soc_pct": self._hw_batt_soc,
                "cells_v": self._hw_batt_cells,  # None if hardware did not report cells
                "temperature_c": self._hw_batt_temp_c,
                "charging": False,
            },
            "error": self._hw_error,
            "timestamp": now,
        }


mavlink_manager = MAVLinkClientManager()
