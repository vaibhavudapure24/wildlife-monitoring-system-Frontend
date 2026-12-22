"""
4S2P Lithium-Ion Battery Context Provider for DroneAI Assistant.
Separates measured telemetry from estimated endurance and never fabricates cells.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any, Dict

_REPO_ROOT = Path(__file__).resolve().parents[3]
if (_REPO_ROOT / "GCS").is_dir() and str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def collect_battery_context() -> Dict[str, Any]:
    try:
        from GCS.backend.bms_adapter import build_gcs_battery_snapshot
        from GCS.backend.mavlink_client import mavlink_manager
        from GCS.backend.safety_guard import safety_guard
        from services.bms_service import bms_service

        telem = mavlink_manager.get_telemetry()
        snap = build_gcs_battery_snapshot(
            telem,
            low_pct=safety_guard.config.low_battery_pct,
            critical_pct=safety_guard.config.critical_battery_pct,
            high_temp_c=safety_guard.config.high_temp_c,
        )
        bms_latest = bms_service.get_latest()
        pack_raw = bms_latest.get("pack") or {}
        cells_v = snap["cells_v"]
        lowest_cell = None
        highest_cell = None
        imbalance_v = None
        if isinstance(cells_v, list) and len(cells_v) > 0:
            nums = [float(v) for v in cells_v]
            min_v = min(nums)
            max_v = max(nums)
            lowest_cell = {"cell": nums.index(min_v) + 1, "voltage_v": round(min_v, 4)}
            highest_cell = {"cell": nums.index(max_v) + 1, "voltage_v": round(max_v, 4)}
            imbalance_v = round(max_v - min_v, 4)

        imbalance_threshold_v = 0.30
        imbalance_warn = imbalance_v is not None and imbalance_v >= imbalance_threshold_v
        protections = dict(bms_latest.get("protections") or {})
        fault_flags = list(bms_latest.get("fault_flags") or [])
        balancing_active = bms_latest.get("balancing_active")
        soh_pct = pack_raw.get("soh_pct") if (not snap["simulated"] or bms_latest.get("connected")) else None

        warnings = {
            **snap["warnings"],
            "cell_imbalance": imbalance_warn,
            "bms_protection_triggered": any(bool(v) for v in protections.values()),
        }
        if warnings["critical_battery"] or warnings["high_temperature"] or warnings["bms_protection_triggered"]:
            health_status = "CRITICAL"
        elif warnings["low_voltage_or_soc"] or warnings["cell_imbalance"] or fault_flags:
            health_status = "WARNING"
        elif snap["voltage_v"] is None and snap["percentage"] is None:
            health_status = "UNAVAILABLE"
        else:
            health_status = "SAFE"

        return {
            "available": True,
            "spec": snap["spec"],
            "source": snap["source"],
            "simulated": snap["simulated"],
            "health_status": health_status,
            "measured": {
                "voltage_v": snap["voltage_v"],
                "percentage": snap["percentage"],
                "current_a": snap["current_a"],
                "power_w": snap["power_w"],
                "temperature_c": snap["temperature_c"],
                "charging_status": snap["charging_status"],
                "cells_v": cells_v,
                "cell_telemetry_available": snap["cell_telemetry_available"],
                "lowest_cell": lowest_cell,
                "highest_cell": highest_cell,
                "cell_imbalance_v": imbalance_v,
                "soh_pct": soh_pct,
                "balancing_active": balancing_active,
                "fault_flags": fault_flags,
            },
            "estimated": {
                "remaining_capacity_ah": snap["remaining_capacity_ah"],
                "remaining_energy_wh": snap["remaining_energy_wh"],
                "estimated_remaining_flight_min": snap["estimated_remaining_flight_min"],
            },
            "warnings": warnings,
            "thresholds": {
                "low_battery_pct": safety_guard.config.low_battery_pct,
                "critical_battery_pct": safety_guard.config.critical_battery_pct,
                "high_temp_c": safety_guard.config.high_temp_c,
                "imbalance_v": imbalance_threshold_v,
            },
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
    except Exception as exc:
        return {
            "available": False,
            "error": str(exc),
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
