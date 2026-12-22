"""
BMS & Drone Telemetry API Router.
Supports ESP32-S3 (BQ76930 + INA228) hardware JSON ingestion and explicit Simulator mode.
"""

from typing import Dict, List, Optional, Any
from fastapi import APIRouter
from pydantic import BaseModel, Field

from integrations.bms import bms_manager, PACK_SPEC

router = APIRouter(prefix="/bms", tags=["Drone & BMS"])


class BMSTelemetryIngest(BaseModel):
    device_id: str = "esp32s3-bms-01"
    pack_voltage_v: Optional[float] = None
    cells_v: List[float] = Field(..., min_length=4, max_length=4)
    current_a: float
    power_w: Optional[float] = None
    soc_pct: float = Field(..., ge=0.0, le=100.0)
    soh_pct: float = Field(98.0, ge=0.0, le=100.0)
    balancing_channels: Optional[List[bool]] = None
    temperatures_c: Dict[str, float] = Field(default_factory=dict)
    drone: Optional[Dict[str, Any]] = None


class BMSSimulatorControl(BaseModel):
    enabled: Optional[bool] = None
    inject_fault: Optional[str] = None  # none | ovp | uvp | ocp | otp | imbalance
    reset: bool = False


class BMSThresholdsUpdate(BaseModel):
    ovp_v: Optional[float] = Field(None, ge=3.5, le=4.5)
    uvp_v: Optional[float] = Field(None, ge=1.8, le=3.5)
    ocp_a: Optional[float] = Field(None, ge=5.0, le=100.0)
    otp_c: Optional[float] = Field(None, ge=30.0, le=85.0)
    imbalance_v: Optional[float] = Field(None, ge=0.05, le=1.0)


@router.get("/schema")
def get_bms_interface_schema():
    """Returns canonical ESP32-S3 (BQ76930 + INA228) JSON interface specification."""
    return {
        "hardware": "ESP32-S3 + TI BQ76930 (4S AFE) + TI INA228 (Current/Power)",
        "pack_spec": PACK_SPEC,
        "transports": {
            "http_ingest": "POST /bms/ingest",
            "websocket_stream": "WS /ws/telemetry",
            "mqtt_topic": "wildlife/drone/bms/telemetry",
            "serial_bridge": "115200 baud newline-delimited JSON -> POST /bms/ingest",
        },
        "example_payload": {
            "device_id": "esp32s3-bms-01",
            "cells_v": [3.842, 3.839, 3.845, 3.840],
            "pack_voltage_v": 15.366,
            "current_a": 14.2,
            "power_w": 218.2,
            "soc_pct": 76.5,
            "soh_pct": 98.2,
            "balancing_channels": [False, False, True, False],
            "temperatures_c": {
                "bq76930_ic": 34.1,
                "cell_bank_a": 31.4,
                "cell_bank_b": 32.0,
                "mosfet": 36.8,
            },
            "drone": {
                "latitude": 20.7804738,
                "longitude": 76.6780264,
                "relative_alt_m": 70.0,
                "heading_deg": 42.0,
                "ground_speed_mps": 8.5,
                "flight_mode": "AUTO_PATROL",
            },
        },
    }


@router.get("/telemetry")
def get_bms_telemetry():
    """Returns latest BMS & Drone telemetry (real hardware if active, else simulator or disconnected)."""
    return bms_manager.get_snapshot()


@router.get("/history")
def get_bms_history():
    """Returns rolling voltage, current, power, SoC, and temperature history."""
    return {"history": bms_manager.get_history()}


@router.post("/ingest")
def ingest_bms_telemetry(payload: BMSTelemetryIngest):
    """Ingests real ESP32-S3 BMS JSON telemetry and switches off simulated mode automatically."""
    return bms_manager.ingest_hardware_payload(payload.model_dump())


@router.post("/simulator")
def control_bms_simulator(ctrl: BMSSimulatorControl):
    """Toggles Simulator mode or injects a temporary protection fault for testing."""
    return bms_manager.set_simulator(
        enabled=ctrl.enabled,
        inject_fault=ctrl.inject_fault,
        reset=ctrl.reset,
    )


@router.put("/thresholds")
def update_bms_thresholds(body: BMSThresholdsUpdate):
    """Updates configurable OVP/UVP/OCP/OTP/imbalance thresholds."""
    return {"thresholds": bms_manager.update_thresholds(body.model_dump())}
