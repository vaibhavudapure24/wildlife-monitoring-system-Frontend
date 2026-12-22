"""
Camera-Ray Ground Target Georeferencing for UAV Wildlife Detections.

Projects the bottom-center pixel of a bounding box through a pinhole camera model,
applies gimbal pitch and UAV attitude (roll, pitch, yaw/heading), and intersects the
3D optical ray with the ground plane to compute real ground GPS coordinates of the animal.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple


def _rot_x(a: float) -> Tuple[Tuple[float, float, float], ...]:
    c, s = math.cos(a), math.sin(a)
    return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))


def _rot_y(a: float) -> Tuple[Tuple[float, float, float], ...]:
    c, s = math.cos(a), math.sin(a)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def _rot_z(a: float) -> Tuple[Tuple[float, float, float], ...]:
    c, s = math.cos(a), math.sin(a)
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def _mat_vec(m: Tuple[Tuple[float, float, float], ...], v: Tuple[float, float, float]) -> Tuple[float, float, float]:
    return (
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    )


def project_bbox_to_ground_gps(
    *,
    bbox: List[float],
    image_width: int,
    image_height: int,
    uav_lat: float,
    uav_lon: float,
    rel_alt_m: float,
    heading_deg: float = 0.0,
    roll_deg: float = 0.0,
    pitch_deg: float = 0.0,
    gimbal_pitch_deg: float = -45.0,
    hfov_deg: float = 78.0,
    vfov_deg: float = 50.0,
    max_ground_range_m: float = 1500.0,
) -> Dict[str, Optional[float]]:
    """
    Computes target WGS84 GPS coordinates for a detected bounding box [x1, y1, x2, y2].
    Uses North-East-Down (NED) convention for attitude/ray intersection.
    """
    alt = max(1.0, float(rel_alt_m))
    w = max(1, int(image_width))
    h = max(1, int(image_height))
    x1, y1, x2, y2 = [float(v) for v in bbox[:4]]

    # Use bottom-center of bounding box (feet/ground contact point)
    px = (x1 + x2) * 0.5
    py = y2 if y2 > y1 else (y1 + y2) * 0.5

    # Normalized image offsets [-1, +1]
    nx = (px - w * 0.5) / (w * 0.5)
    ny = (py - h * 0.5) / (h * 0.5)

    tan_hx = math.tan(math.radians(hfov_deg * 0.5))
    tan_vy = math.tan(math.radians(vfov_deg * 0.5))

    # Optical forward vector in NED body frame when gimbal pitch = 0: +X forward, +Y right, +Z down
    ray_cam = (1.0, nx * tan_hx, ny * tan_vy)
    norm = math.sqrt(sum(c * c for c in ray_cam)) or 1.0
    ray_cam = (ray_cam[0] / norm, ray_cam[1] / norm, ray_cam[2] / norm)

    # Apply gimbal pitch + UAV pitch, roll, yaw(heading)
    total_pitch = math.radians(pitch_deg + gimbal_pitch_deg)
    roll_rad = math.radians(roll_deg)
    yaw_rad = math.radians(heading_deg)

    v = _mat_vec(_rot_y(total_pitch), ray_cam)
    v = _mat_vec(_rot_x(roll_rad), v)
    v_ned = _mat_vec(_rot_z(yaw_rad), v)

    # In NED, down component v_ned[2] > 0 means ray points downward toward ground
    down = v_ned[2]
    if down <= 0.05:
        # Ray points near/above horizon; clamp conservatively along heading
        slant = max_ground_range_m
        north_m = math.cos(yaw_rad) * min(max_ground_range_m, alt * 4.0)
        east_m = math.sin(yaw_rad) * min(max_ground_range_m, alt * 4.0)
    else:
        slant = min(max_ground_range_m, alt / down)
        north_m = v_ned[0] * slant
        east_m = v_ned[1] * slant
        horiz = math.hypot(north_m, east_m)
        if horiz > max_ground_range_m and horiz > 0:
            scale = max_ground_range_m / horiz
            north_m *= scale
            east_m *= scale

    ground_dist = math.hypot(north_m, east_m)
    # WGS84 local offset meters -> degrees
    dlat = north_m / 111320.0
    dlon = east_m / (111320.0 * max(0.1, math.cos(math.radians(uav_lat))))

    return {
        "target_lat": round(uav_lat + dlat, 7),
        "target_lon": round(uav_lon + dlon, 7),
        "north_offset_m": round(north_m, 2),
        "east_offset_m": round(east_m, 2),
        "ground_distance_m": round(ground_dist, 2),
        "slant_range_m": round(slant, 2),
    }
