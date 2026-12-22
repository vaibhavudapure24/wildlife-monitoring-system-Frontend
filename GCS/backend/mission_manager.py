"""
GCS Mission Planning & MAVLink Upload Manager.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from .models import GCSMission, GCSMissionWaypoint
from .safety_guard import haversine_m


def compute_mission_metrics(waypoints: List[Dict[str, Any]], home_lat: float, home_lon: float, rtl: bool) -> Dict[str, float]:
    total_dist = 0.0
    total_time = 0.0
    prev_lat, prev_lon = home_lat, home_lon
    for wp in waypoints:
        lat, lon = float(wp["lat"]), float(wp["lon"])
        seg = haversine_m(prev_lat, prev_lon, lat, lon)
        speed = max(1.0, float(wp.get("speed_mps", 8.0)))
        total_dist += seg
        total_time += (seg / speed) + float(wp.get("hold_seconds", 0.0))
        prev_lat, prev_lon = lat, lon
    if rtl and waypoints:
        back = haversine_m(prev_lat, prev_lon, home_lat, home_lon)
        total_dist += back
        total_time += back / max(1.0, float(waypoints[-1].get("speed_mps", 8.0)))
    return {
        "total_distance_m": round(total_dist, 1),
        "estimated_duration_s": round(total_time, 1),
    }


def serialize_mission(m: GCSMission) -> Dict[str, Any]:
    return {
        "id": m.id,
        "name": m.name,
        "status": m.status,
        "is_simulated": m.is_simulated,
        "rtl_on_complete": m.rtl_on_complete,
        "default_alt_m": m.default_alt_m,
        "default_speed_mps": m.default_speed_mps,
        "total_distance_m": m.total_distance_m,
        "estimated_duration_s": m.estimated_duration_s,
        "active_waypoint_seq": m.active_waypoint_seq,
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "waypoints": [
            {
                "id": wp.id,
                "seq": wp.seq,
                "lat": wp.lat,
                "lon": wp.lon,
                "alt_m": wp.alt_m,
                "speed_mps": wp.speed_mps,
                "action": wp.action,
                "hold_seconds": wp.hold_seconds,
            }
            for wp in m.waypoints
        ],
    }


def save_mission(
    db: Session,
    *,
    name: str,
    waypoints: List[Dict[str, Any]],
    rtl_on_complete: bool,
    default_alt_m: float,
    default_speed_mps: float,
    is_simulated: bool,
    home_lat: float,
    home_lon: float,
    status: str = "uploaded",
) -> GCSMission:
    metrics = compute_mission_metrics(waypoints, home_lat, home_lon, rtl_on_complete)
    mission = GCSMission(
        name=name,
        status=status,
        is_simulated=is_simulated,
        rtl_on_complete=rtl_on_complete,
        default_alt_m=default_alt_m,
        default_speed_mps=default_speed_mps,
        total_distance_m=metrics["total_distance_m"],
        estimated_duration_s=metrics["estimated_duration_s"],
        created_at=dt.datetime.now(dt.timezone.utc),
    )
    db.add(mission)
    db.flush()

    for idx, wp in enumerate(waypoints):
        db.add(
            GCSMissionWaypoint(
                mission_id=mission.id,
                seq=idx,
                lat=float(wp["lat"]),
                lon=float(wp["lon"]),
                alt_m=float(wp.get("alt_m", default_alt_m)),
                speed_mps=float(wp.get("speed_mps", default_speed_mps)),
                action=str(wp.get("action", "WAYPOINT")),
                hold_seconds=float(wp.get("hold_seconds", 0.0)),
            )
        )
    db.commit()
    db.refresh(mission)
    return mission
