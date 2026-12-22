"""
Drone & Battery Management System (BMS) Router.

Exposes:
- POST /battery/telemetry (ESP32-S3 BQ76930 + INA228 HTTP ingest)
- GET /battery/latest
- GET /battery/history
- GET/PUT /battery/thresholds
- GET /endurance/estimate
- POST /drone/position (+ GET /drone/position)
- Backwards-compatible /bms/* aliases for the React frontend
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from api.dependencies import Principal, require_admin, require_viewer
from integrations.bms import PACK_SPEC
from schemas import (
    BatteryTelemetryIngestSchema,
    BatteryThresholdsSchema,
    DronePositionSchema,
)
from services.bms_service import bms_service

router = APIRouter(tags=["Drone & BMS"])


@router.post("/battery/telemetry", summary="Ingest ESP32-S3 BMS telemetry JSON")
def post_battery_telemetry(
    payload: BatteryTelemetryIngestSchema,
    _principal: Principal = Depends(require_viewer),
):
    return bms_service.ingest_hardware(payload.model_dump(by_alias=False))


@router.get("/battery/latest", summary="Latest 4S2P pack, cell voltages, temps, SoC & protections")
def get_battery_latest(_principal: Principal = Depends(require_viewer)):
    return bms_service.get_latest()


@router.get("/battery/history", summary="Battery telemetry time-series history")
def get_battery_history(
    limit: int = Query(100, ge=1, le=2000),
    _principal: Principal = Depends(require_viewer),
):
    return bms_service.get_history(limit=limit)


@router.get("/battery/thresholds", summary="Get BMS OVP/UVP/OCP/OTP/Imbalance thresholds")
def get_battery_thresholds(_principal: Principal = Depends(require_viewer)):
    return {
        "thresholds": bms_service.manager.update_thresholds({}),
        "defaults": {
            "ovp_v": 4.30,
            "uvp_v": 2.40,
            "ocp_a": 40.0,
            "otp_c": 55.0,
            "imbalance_v": 0.30,
        },
        "simulated": bool(bms_service.manager.simulator_enabled and bms_service.manager._latest_hardware is None),
    }


@router.put("/battery/thresholds", summary="Update BMS protection thresholds (admin)")
def put_battery_thresholds(
    body: BatteryThresholdsSchema,
    _admin: Principal = Depends(require_admin),
):
    updated = bms_service.manager.update_thresholds(body.model_dump())
    return {"status": "updated", "thresholds": updated}


@router.get("/endurance/estimate", summary="Estimate remaining drone flight time, range, and RTH reserve")
def get_endurance_estimate(
    payload: float = Query(0.6, ge=0.0, le=5.0, description="Payload mass in kg"),
    speed: float = Query(10.0, ge=1.0, le=35.0, description="Cruise airspeed in m/s"),
    wind: float = Query(0.0, ge=-20.0, le=25.0, description="Headwind (+) or tailwind (-) in m/s"),
    soc: Optional[float] = Query(None, ge=0.0, le=100.0, description="Override SoC %"),
    avg_power: Optional[float] = Query(None, gt=0.0, le=2000.0, description="Measured average power in W"),
    _principal: Principal = Depends(require_viewer),
):
    return bms_service.estimate_endurance(
        payload_kg=payload,
        cruise_speed_mps=speed,
        wind_speed_mps=wind,
        soc_pct=soc,
        avg_power_w=avg_power,
    )


@router.post("/drone/position", summary="Update live drone GPS/altitude/speed for tactical map")
def post_drone_position(
    body: DronePositionSchema,
    _principal: Principal = Depends(require_viewer),
):
    return bms_service.update_drone_position(body.model_dump())


@router.get("/drone/position", summary="Get current drone GPS position and flight dynamics")
def get_drone_position(_principal: Principal = Depends(require_viewer)):
    return {
        "drone": bms_service.manager.drone_adapter.get_telemetry(),
        "mavlink_connected": bms_service.manager.drone_adapter.is_connected,
        "simulated": bool(bms_service.manager.simulator_enabled and bms_service.manager._latest_hardware is None),
    }


@router.post("/drone/mavlink/command", status_code=501, summary="Direct MAVLink flight controller command (optional)")
def mavlink_command_not_implemented(_admin: Principal = Depends(require_admin)):
    from fastapi import HTTPException

    raise HTTPException(
        status_code=501,
        detail="Active MAVLink autopilot command link is not implemented in this runtime; use POST /drone/position for telemetry tracking.",
    )


# ---------------------------------------------------------------------------
# Frontend backwards-compatible /bms/* routes
# ---------------------------------------------------------------------------

@router.get("/bms/schema")
def get_bms_interface_schema(_principal: Principal = Depends(require_viewer)):
    return {
        "hardware": "ESP32-S3 + TI BQ76930 (4S AFE) + TI INA228 (Current/Power)",
        "pack_spec": PACK_SPEC,
        "transports": {
            "http_ingest": "POST /battery/telemetry",
            "websocket_stream": "WS /ws/telemetry",
            "mqtt_topic": "wildlife/drone/bms/telemetry",
            "serial_bridge": "scripts/bms_serial_bridge.py (115200 baud)",
        },
    }


@router.get("/bms/telemetry")
def get_bms_telemetry_legacy(_principal: Principal = Depends(require_viewer)):
    return bms_service.get_latest()


@router.get("/bms/history")
def get_bms_history_legacy(_principal: Principal = Depends(require_viewer)):
    data = bms_service.get_history()
    return {"history": data["live_buffer"], "records": data["records"], "simulated": data["simulated"]}


@router.post("/bms/ingest")
def ingest_bms_legacy(
    payload: BatteryTelemetryIngestSchema,
    _principal: Principal = Depends(require_viewer),
):
    return bms_service.ingest_hardware(payload.model_dump(by_alias=False))


@router.post("/bms/simulator")
def control_bms_simulator(
    body: dict,
    _principal: Principal = Depends(require_viewer),
):
    if body.get("reset"):
        with bms_service.manager._lock:
            bms_service.manager._latest_hardware = None
            bms_service.manager.last_hardware_ts = None
    return bms_service.manager.set_simulator(
        enabled=body.get("enabled"),
        inject_fault=body.get("inject_fault"),
        reset=bool(body.get("reset", False)),
    )


@router.post("/bms/thresholds")
def update_bms_thresholds_legacy(
    body: BatteryThresholdsSchema,
    _principal: Principal = Depends(require_viewer),
):
    return {"thresholds": bms_service.manager.update_thresholds(body.model_dump())}
