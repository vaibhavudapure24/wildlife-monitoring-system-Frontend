"""
Pydantic v2 schemas for the Ground Control Station (GCS) API.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class GCSConnectSchema(BaseModel):
    transport: Literal["simulation", "udp", "tcp", "serial"] = "simulation"
    uri: Optional[str] = Field(None, description="e.g. udp:0.0.0.0:14550, tcp:127.0.0.1:5760, /dev/ttyACM0")
    baud: int = Field(57600, ge=9600, le=921600)
    heartbeat_timeout_s: float = Field(5.0, ge=1.0, le=30.0)


class GCSCommandSchema(BaseModel):
    command: Literal[
        "ARM",
        "DISARM",
        "TAKEOFF",
        "LAND",
        "RTL",
        "HOLD",
        "SET_MODE",
        "EMERGENCY_STOP",
        "MISSION_START",
        "MISSION_PAUSE",
    ]
    confirmed: bool = Field(False, description="Explicit operator confirmation required for critical commands")
    altitude_m: Optional[float] = Field(None, ge=2.0, le=400.0)
    flight_mode: Optional[str] = None
    allow_simulation_execution: bool = Field(
        True,
        description="When operating in SIMULATION mode, only transitions simulated state (never sends MAVLink).",
    )


class GCSSafetyConfigSchema(BaseModel):
    hardware_control_enabled: Optional[bool] = None
    min_altitude_m: Optional[float] = Field(None, ge=1.0, le=50.0)
    max_altitude_m: Optional[float] = Field(None, ge=10.0, le=500.0)
    max_distance_home_m: Optional[float] = Field(None, ge=50.0, le=20000.0)
    enforce_geofence: Optional[bool] = None
    low_battery_pct: Optional[float] = Field(None, ge=10.0, le=50.0)
    critical_battery_pct: Optional[float] = Field(None, ge=5.0, le=30.0)
    high_temp_c: Optional[float] = Field(None, ge=35.0, le=80.0)
    audio_alerts_enabled: Optional[bool] = None


class WaypointInputSchema(BaseModel):
    seq: Optional[int] = Field(None, ge=0)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    alt_m: float = Field(50.0, ge=5.0, le=400.0)
    speed_mps: float = Field(8.0, ge=1.0, le=30.0)
    action: Literal["WAYPOINT", "TAKEOFF", "LOITER", "RTL", "LAND"] = "WAYPOINT"
    hold_seconds: float = Field(0.0, ge=0.0, le=300.0)


class MissionUploadSchema(BaseModel):
    name: str = Field("Wildlife Patrol Mission", min_length=1, max_length=120)
    rtl_on_complete: bool = True
    default_alt_m: float = Field(50.0, ge=5.0, le=400.0)
    default_speed_mps: float = Field(8.0, ge=1.0, le=30.0)
    waypoints: List[WaypointInputSchema] = Field(..., min_length=1, max_length=200)


class SimWildlifeTriggerSchema(BaseModel):
    species: str = Field("elephant", min_length=1, max_length=64)
    confidence: float = Field(0.91, ge=0.1, le=1.0)
    count: int = Field(1, ge=1, le=20)
    notes: Optional[str] = None


class SimFaultSchema(BaseModel):
    fault: Optional[Literal["low_battery", "critical_battery", "gps_loss", "link_loss", "high_temp", "geofence_breach"]] = None
