"""
Pydantic v2 schemas for the AI Wildlife Monitoring & BMS Backend.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class APIErrorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    error: bool = True
    status_code: int
    code: str
    message: str
    details: Optional[Any] = None
    timestamp: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str
    username: str


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=4, max_length=128)


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=80)
    password: str = Field(..., min_length=6, max_length=128)
    email: Optional[str] = None
    role: str = Field("viewer", pattern="^(admin|viewer)$")


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: Optional[str] = None
    role: str
    is_active: bool
    created_at: dt.datetime


class CameraCreateSchema(BaseModel):
    camera_id: str = Field(..., min_length=2, max_length=100)
    name: str = Field(..., min_length=2, max_length=150)
    camera_type: str = Field("rtsp")
    url: str = Field(..., min_length=1, max_length=500)
    fps: float = Field(30.0, ge=1.0, le=120.0)
    resolution_w: int = Field(1280, ge=160, le=7680)
    resolution_h: int = Field(720, ge=120, le=4320)
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None
    gps_alt: Optional[float] = None
    meters_per_pixel: float = Field(0.05, gt=0.0, le=10.0)
    night_vision_enabled: bool = False


class CameraUpdateSchema(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    fps: Optional[float] = Field(None, ge=1.0, le=120.0)
    meters_per_pixel: Optional[float] = Field(None, gt=0.0, le=10.0)
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None
    gps_alt: Optional[float] = None
    night_vision_enabled: Optional[bool] = None
    is_active: Optional[bool] = None


class GeofenceCreateSchema(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    zone_type: str = Field("perimeter", pattern="^(perimeter|restricted|corridor)$")
    polygon: List[List[float]] = Field(default_factory=list)
    center_lat: Optional[float] = None
    center_lon: Optional[float] = None
    radius_m: Optional[float] = Field(None, gt=0.0)
    is_active: bool = True


class JobStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_type: str
    status: str
    filename: Optional[str] = None
    progress_pct: float
    result: Optional[Any] = None
    error_message: Optional[str] = None
    created_at: dt.datetime
    updated_at: dt.datetime


class BatteryTelemetryIngestSchema(BaseModel):
    device_id: str = "esp32s3-bms-01"
    pack_v: Optional[float] = Field(None, alias="pack_voltage_v")
    cells_v: List[float] = Field(..., min_length=4, max_length=4)
    current_a: float
    power_w: Optional[float] = None
    soc: Optional[float] = Field(None, alias="soc_pct", ge=0.0, le=100.0)
    soh: float = Field(98.0, alias="soh_pct", ge=0.0, le=100.0)
    coulomb_mah_delta: Optional[float] = None
    dt_sec: Optional[float] = Field(None, gt=0.0, le=3600.0)
    balancing_channels: Optional[List[bool]] = None
    temperatures_c: Dict[str, float] = Field(default_factory=dict)
    drone: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(populate_by_name=True)


class BatteryThresholdsSchema(BaseModel):
    ovp_v: Optional[float] = Field(None, ge=3.5, le=4.5)
    uvp_v: Optional[float] = Field(None, ge=1.8, le=3.5)
    ocp_a: Optional[float] = Field(None, ge=5.0, le=100.0)
    otp_c: Optional[float] = Field(None, ge=30.0, le=85.0)
    imbalance_v: Optional[float] = Field(None, ge=0.05, le=1.0)


class DronePositionSchema(BaseModel):
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    alt: float = Field(70.0, ge=0.0, le=10000.0)
    speed: float = Field(0.0, ge=0.0, le=100.0)
    heading_deg: Optional[float] = Field(None, ge=0.0, le=360.0)
    flight_mode: Optional[str] = None


class ModelActivateSchema(BaseModel):
    model_path: str = Field(..., min_length=1)
    confidence_threshold: Optional[float] = Field(None, ge=0.05, le=0.99)
    device: Optional[str] = None


class TrainingStartSchema(BaseModel):
    data_yaml: str = "configs/wildlife_dataset.yaml"
    model_weights: str = "models/yolo11n.pt"
    base_model: Optional[str] = None
    model_type: Optional[str] = None
    epochs: int = Field(50, ge=1, le=500)
    batch_size: int = Field(16, ge=1, le=128)
    batch: Optional[int] = Field(None, ge=1, le=128)
    imgsz: int = Field(640, ge=128, le=1280)
    device: str = "auto"


class ReportCreateSchema(BaseModel):
    report_type: str = Field("daily", pattern="^(daily|weekly|monthly)$")
    report_format: str = Field("pdf", pattern="^(pdf|csv)$")
