"""
Additive SQLAlchemy ORM models for the Ground Control Station (GCS).
Reuses the existing `database.models.Base` so all tables live in the same database
without altering existing wildlife monitoring tables.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from database.models import Base  # noqa: E402


class GCSMission(Base):
    __tablename__ = "gcs_missions"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    status = Column(String(32), default="draft")  # draft | uploaded | active | paused | completed | aborted
    is_simulated = Column(Boolean, default=True)
    rtl_on_complete = Column(Boolean, default=True)
    default_alt_m = Column(Float, default=50.0)
    default_speed_mps = Column(Float, default=8.0)
    total_distance_m = Column(Float, default=0.0)
    estimated_duration_s = Column(Float, default=0.0)
    active_waypoint_seq = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: dt.datetime.now(dt.timezone.utc))
    updated_at = Column(
        DateTime,
        default=lambda: dt.datetime.now(dt.timezone.utc),
        onupdate=lambda: dt.datetime.now(dt.timezone.utc),
    )

    waypoints = relationship(
        "GCSMissionWaypoint",
        back_populates="mission",
        cascade="all, delete-orphan",
        order_by="GCSMissionWaypoint.seq",
    )


class GCSMissionWaypoint(Base):
    __tablename__ = "gcs_mission_waypoints"

    id = Column(Integer, primary_key=True, index=True)
    mission_id = Column(Integer, ForeignKey("gcs_missions.id", ondelete="CASCADE"), nullable=False, index=True)
    seq = Column(Integer, nullable=False)
    lat = Column(Float, nullable=False)
    lon = Column(Float, nullable=False)
    alt_m = Column(Float, default=50.0)
    speed_mps = Column(Float, default=8.0)
    action = Column(String(32), default="WAYPOINT")  # WAYPOINT | TAKEOFF | LOITER | RTL | LAND
    hold_seconds = Column(Float, default=0.0)

    mission = relationship("GCSMission", back_populates="waypoints")


class GCSFlightLog(Base):
    __tablename__ = "gcs_flight_logs"

    id = Column(Integer, primary_key=True, index=True)
    flight_uid = Column(String(64), unique=True, nullable=False, index=True)
    mode = Column(String(24), default="SIMULATION")  # SIMULATION | HARDWARE
    connection_uri = Column(String(160), default="sim://local")
    started_at = Column(DateTime, default=lambda: dt.datetime.now(dt.timezone.utc), index=True)
    ended_at = Column(DateTime, nullable=True)
    duration_s = Column(Float, default=0.0)
    max_altitude_m = Column(Float, default=0.0)
    max_speed_mps = Column(Float, default=0.0)
    distance_flown_m = Column(Float, default=0.0)
    min_battery_soc = Column(Float, default=100.0)
    wildlife_detections = Column(Integer, default=0)
    summary = Column(Text, nullable=True)


class GCSCommandAudit(Base):
    __tablename__ = "gcs_command_audit"

    id = Column(Integer, primary_key=True, index=True)
    command = Column(String(48), nullable=False, index=True)
    params_json = Column(Text, default="{}")
    operator = Column(String(80), default="unknown")
    execution_mode = Column(String(24), default="SIMULATION")  # SIMULATION | HARDWARE
    accepted = Column(Boolean, default=False)
    ack_message = Column(String(300), nullable=False)
    timestamp = Column(DateTime, default=lambda: dt.datetime.now(dt.timezone.utc), index=True)
