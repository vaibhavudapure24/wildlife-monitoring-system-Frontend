"""
4S2P Lithium-Ion Battery Adapter for GCS.

Reuses the existing `backend/services/bms_service.py` while strictly obeying:
- 4S2P Lithium-ion specs (14.4V nominal / 16.8V max, 10Ah, 144Wh)
- Never fabricate individual cell voltages if neither the ESP32 BMS nor MAVLink provides them
- Distinguish real BMS hardware telemetry from SIMULATION telemetry
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from services.bms_service import bms_service

GCS_PACK_SPEC: Dict[str, Any] = {
    "chemistry": "Lithium-ion",
    "configuration": "4S2P",
    "nominal_voltage_v": float(os.getenv("GCS_BATT_NOMINAL_V", "14.4")),
    "max_voltage_v": 16.8,
    "capacity_ah": 10.0,
    "capacity_mah": 10000,
    "energy_wh": float(os.getenv("GCS_BATT_ENERGY_WH", "144.0")),
}


def build_gcs_battery_snapshot(
    mav_telemetry: Dict[str, Any],
    *,
    low_pct: float = 30.0,
    critical_pct: float = 18.0,
    high_temp_c: float = 55.0,
) -> Dict[str, Any]:
    """Combines ESP32 BMS telemetry (if live) and MAVLink battery telemetry without fabricating cells."""
    bms_latest = bms_service.get_latest()
    bms_has_real_hw = bool(bms_latest.get("connected") and not bms_latest.get("is_simulated"))
    is_sim = bool(mav_telemetry.get("simulated", True)) and not bms_has_real_hw

    mav_batt = mav_telemetry.get("mavlink_battery") or {}

    if bms_has_real_hw:
        pack = bms_latest.get("pack") or {}
        raw_cells = bms_latest.get("cells_v")
        cells_v: Optional[List[float]] = raw_cells if isinstance(raw_cells, list) and len(raw_cells) > 0 else None
        temps = list((bms_latest.get("temperatures_c") or {}).values())
        temp_c: Optional[float] = round(max(temps), 1) if temps else None
        voltage_v = pack.get("voltage_v")
        current_a = pack.get("current_a")
        soc_pct = pack.get("soc_pct")
        source = "esp32_bms_hardware"
    elif not mav_telemetry.get("simulated", True):
        # Real MAVLink flight controller telemetry: never fabricate unavailable cells
        voltage_v = mav_batt.get("voltage_v")
        current_a = mav_batt.get("current_a")
        soc_pct = mav_batt.get("soc_pct")
        raw_cells = mav_batt.get("cells_v")
        cells_v = raw_cells if isinstance(raw_cells, list) and len(raw_cells) > 0 else None
        temp_c = mav_batt.get("temperature_c")
        source = "mavlink_hardware"
    else:
        voltage_v = mav_batt.get("voltage_v")
        current_a = mav_batt.get("current_a")
        soc_pct = mav_batt.get("soc_pct")
        cells_v = mav_batt.get("cells_v")
        temp_c = mav_batt.get("temperature_c")
        source = "simulation"

    remaining_ah = round(GCS_PACK_SPEC["capacity_ah"] * (float(soc_pct) / 100.0), 2) if soc_pct is not None else None
    remaining_wh = round(GCS_PACK_SPEC["energy_wh"] * (float(soc_pct) / 100.0), 2) if soc_pct is not None else None

    power_w = round(float(voltage_v) * float(current_a), 2) if (voltage_v is not None and current_a is not None) else None
    # Remaining flight time (min) from current power draw or 165W cruise baseline
    eff_power = power_w if (power_w is not None and power_w > 30.0) else 165.0
    rem_min = round((remaining_wh / eff_power) * 60.0, 1) if remaining_wh is not None else None

    low_warn = soc_pct is not None and float(soc_pct) <= low_pct
    crit_warn = soc_pct is not None and float(soc_pct) <= critical_pct
    temp_warn = temp_c is not None and float(temp_c) >= high_temp_c

    if current_a is not None:
        charge_status = "CHARGING" if float(current_a) < -0.2 else ("DISCHARGING" if float(current_a) > 0.2 else "IDLE")
    else:
        charge_status = "UNKNOWN"

    return {
        "spec": GCS_PACK_SPEC,
        "source": source,
        "simulated": is_sim,
        "voltage_v": voltage_v,
        "percentage": soc_pct,
        "current_a": current_a,
        "power_w": power_w,
        "remaining_capacity_ah": remaining_ah,
        "remaining_energy_wh": remaining_wh,
        "temperature_c": temp_c,
        "charging_status": charge_status,
        "cells_v": cells_v,
        "cell_telemetry_available": bool(cells_v),
        "estimated_remaining_flight_min": rem_min,
        "warnings": {
            "low_voltage_or_soc": low_warn,
            "critical_battery": crit_warn,
            "high_temperature": temp_warn,
        },
    }
