"""
ESP32-S3 BMS (BQ76930 + INA228) Hardware Bridge & Simulator.

Defines the canonical JSON telemetry interface for a 4S2P Li-ion battery pack
(8x 21700 5000 mAh, 14.8V nominal / 16.8V max, ~148 Wh, 40A continuous).
Supports real hardware ingestion via HTTP/Serial/MQTT bridge as well as an
explicit Simulator mode (always flagged with `is_simulated=True`).
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass, asdict
from typing import Any, Deque, Dict, List, Optional

from integrations.drone import DroneTelemetryAdapter
from utils.logger import get_logger

logger = get_logger(__name__)

PACK_SPEC: Dict[str, Any] = {
    "chemistry": "4S2P Li-ion (21700)",
    "cell_count_series": 4,
    "cell_count_parallel": 2,
    "total_cells": 8,
    "cell_model": "21700 5000 mAh",
    "nominal_voltage_v": 14.8,
    "max_voltage_v": 16.8,
    "capacity_mah": 10000,
    "energy_wh": 148.0,
    "continuous_current_a": 40.0,
    "afe_ic": "TI BQ76930",
    "fuel_gauge_ic": "TI INA228",
    "mcu": "ESP32-S3",
}


@dataclass
class BMSThresholds:
    ovp_v: float = 4.30
    uvp_v: float = 2.40
    ocp_a: float = 40.0
    otp_c: float = 55.0
    imbalance_v: float = 0.30


class BMSManager:
    """Thread-safe manager for real ESP32-S3 BMS ingestion and Simulator mode."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.thresholds = BMSThresholds()
        self.simulator_enabled: bool = True
        self.injected_fault: Optional[str] = None
        self.last_hardware_ts: Optional[float] = None
        self.hardware_timeout_sec: float = 10.0

        self.drone_adapter = DroneTelemetryAdapter()
        self.drone_adapter.connect()

        self._sim_soc: float = 84.0
        self._sim_start_ts: float = time.time()
        self._latest_hardware: Optional[Dict[str, Any]] = None
        self._history: Deque[Dict[str, Any]] = deque(maxlen=180)

    def update_thresholds(self, updates: Dict[str, float]) -> Dict[str, float]:
        with self._lock:
            for field_name in ("ovp_v", "uvp_v", "ocp_a", "otp_c", "imbalance_v"):
                if field_name in updates and updates[field_name] is not None:
                    setattr(self.thresholds, field_name, float(updates[field_name]))
            return asdict(self.thresholds)

    def set_simulator(
        self,
        enabled: Optional[bool] = None,
        inject_fault: Optional[str] = None,
        reset: bool = False,
    ) -> Dict[str, Any]:
        with self._lock:
            if enabled is not None:
                self.simulator_enabled = bool(enabled)
            if inject_fault is not None:
                self.injected_fault = None if inject_fault == "none" else inject_fault
            if reset:
                self._sim_soc = 96.0
                self.injected_fault = None
                self._history.clear()
            return {
                "simulator_enabled": self.simulator_enabled,
                "injected_fault": self.injected_fault,
            }

    def _evaluate_protections(
        self,
        cells_v: List[float],
        current_a: float,
        temps_c: Dict[str, float],
    ) -> Dict[str, Any]:
        max_cell = max(cells_v)
        min_cell = min(cells_v)
        delta_v = round(max_cell - min_cell, 4)
        max_temp = max(temps_c.values()) if temps_c else 0.0

        protections = {
            "ovp": max_cell >= self.thresholds.ovp_v,
            "uvp": min_cell <= self.thresholds.uvp_v,
            "ocp": abs(current_a) >= self.thresholds.ocp_a,
            "otp": max_temp >= self.thresholds.otp_c,
            "imbalance": delta_v >= self.thresholds.imbalance_v,
        }
        return {"protections": protections, "cell_delta_v": delta_v}

    def ingest_hardware_payload(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Accepts a real JSON payload from ESP32-S3 (BQ76930 + INA228)."""
        now = time.time()
        cells_v = [round(float(v), 4) for v in payload["cells_v"][:4]]
        while len(cells_v) < 4:
            cells_v.append(round(float(payload.get("pack_voltage_v", 14.8)) / 4.0, 4))

        raw_pack_v = payload.get("pack_voltage_v")
        pack_v = round(float(raw_pack_v if raw_pack_v is not None else sum(cells_v)), 3)
        current_a = round(float(payload["current_a"]), 3)
        raw_power_w = payload.get("power_w")
        power_w = round(float(raw_power_w if raw_power_w is not None else pack_v * current_a), 2)
        soc_pct = max(0.0, min(100.0, round(float(payload["soc_pct"]), 2)))
        soh_pct = max(0.0, min(100.0, round(float(payload.get("soh_pct") or 98.0), 2)))
        temps = {k: round(float(v), 2) for k, v in (payload.get("temperatures_c") or {}).items()}
        if not temps:
            temps = {"bq76930_ic": 30.0, "cell_bank_a": 29.0, "cell_bank_b": 29.5, "mosfet": 31.0}

        raw_bal = payload.get("balancing_channels") or [False, False, False, False]
        balancing = [bool(x) for x in raw_bal[:4]]
        while len(balancing) < 4:
            balancing.append(False)

        eval_res = self._evaluate_protections(cells_v, current_a, temps)
        remaining_wh = PACK_SPEC["energy_wh"] * (soc_pct / 100.0)
        draw_w = max(power_w, 35.0)
        remaining_min = round((remaining_wh / draw_w) * 60.0, 1)
        rth_reserve_min = 8.0

        drone_data = payload.get("drone") or self.drone_adapter.get_telemetry()

        snapshot = {
            "connected": True,
            "source": "hardware",
            "is_simulated": False,
            "device_id": payload.get("device_id", "esp32s3-bms-01"),
            "timestamp": now,
            "pack_spec": PACK_SPEC,
            "pack": {
                "voltage_v": pack_v,
                "current_a": current_a,
                "power_w": power_w,
                "soc_pct": soc_pct,
                "soh_pct": soh_pct,
            },
            "cells_v": cells_v,
            "cell_delta_v": eval_res["cell_delta_v"],
            "balancing_channels": balancing,
            "temperatures_c": temps,
            "protections": eval_res["protections"],
            "thresholds": asdict(self.thresholds),
            "flight_estimate": {
                "remaining_min": remaining_min,
                "rth_reserve_min": rth_reserve_min,
                "rth_warning": remaining_min <= rth_reserve_min or soc_pct <= 22.0,
            },
            "drone": drone_data,
        }

        with self._lock:
            self.last_hardware_ts = now
            self._latest_hardware = snapshot
            self._history.append({
                "timestamp": now,
                "voltage_v": pack_v,
                "current_a": current_a,
                "power_w": power_w,
                "soc_pct": soc_pct,
                "max_temp_c": max(temps.values()),
                "is_simulated": False,
            })

        return snapshot

    def _generate_simulated_snapshot(self) -> Dict[str, Any]:
        now = time.time()
        elapsed = now - self._sim_start_ts
        self.drone_adapter.update_mock_flight(1.0)
        drone = self.drone_adapter.get_telemetry()

        # Gentle realistic discharge cycle between 96% and 18%
        self._sim_soc = max(18.0, self._sim_soc - 0.012)
        base_cell_v = 3.25 + (self._sim_soc / 100.0) * 0.90
        ripple = 0.015 * math.sin(elapsed * 0.6)
        cells_v = [
            round(base_cell_v + ripple, 4),
            round(base_cell_v - 0.008 + ripple * 0.5, 4),
            round(base_cell_v + 0.011 - ripple * 0.3, 4),
            round(base_cell_v - 0.004 + ripple * 0.8, 4),
        ]
        current_a = round(14.5 + 3.2 * math.sin(elapsed * 0.35), 2)
        temps = {
            "bq76930_ic": round(34.2 + 1.1 * math.sin(elapsed * 0.12), 2),
            "cell_bank_a": round(31.8 + 0.9 * math.cos(elapsed * 0.10), 2),
            "cell_bank_b": round(32.4 + 0.8 * math.sin(elapsed * 0.14), 2),
            "mosfet": round(37.5 + 1.5 * math.sin(elapsed * 0.20), 2),
        }

        # Apply optional fault injection for UI/protection verification
        if self.injected_fault == "ovp":
            cells_v[0] = round(self.thresholds.ovp_v + 0.04, 4)
        elif self.injected_fault == "uvp":
            cells_v[2] = round(self.thresholds.uvp_v - 0.08, 4)
        elif self.injected_fault == "ocp":
            current_a = round(self.thresholds.ocp_a + 3.5, 2)
        elif self.injected_fault == "otp":
            temps["mosfet"] = round(self.thresholds.otp_c + 4.2, 2)
        elif self.injected_fault == "imbalance":
            cells_v[1] = round(cells_v[0] - (self.thresholds.imbalance_v + 0.06), 4)

        pack_v = round(sum(cells_v), 3)
        power_w = round(pack_v * current_a, 2)
        max_c = max(cells_v)
        balancing = [c >= (max_c - 0.012) and (max(cells_v) - min(cells_v)) > 0.015 for c in cells_v]

        eval_res = self._evaluate_protections(cells_v, current_a, temps)
        remaining_wh = PACK_SPEC["energy_wh"] * (self._sim_soc / 100.0)
        remaining_min = round((remaining_wh / max(power_w, 40.0)) * 60.0, 1)
        rth_reserve_min = 8.0

        drone["battery_pct"] = round(self._sim_soc, 1)

        snapshot = {
            "connected": True,
            "source": "simulator",
            "is_simulated": True,
            "device_id": "esp32s3-bms-simulator",
            "timestamp": now,
            "pack_spec": PACK_SPEC,
            "pack": {
                "voltage_v": pack_v,
                "current_a": current_a,
                "power_w": power_w,
                "soc_pct": round(self._sim_soc, 2),
                "soh_pct": 98.4,
            },
            "cells_v": cells_v,
            "cell_delta_v": eval_res["cell_delta_v"],
            "balancing_channels": balancing,
            "temperatures_c": temps,
            "protections": eval_res["protections"],
            "thresholds": asdict(self.thresholds),
            "flight_estimate": {
                "remaining_min": remaining_min,
                "rth_reserve_min": rth_reserve_min,
                "rth_warning": remaining_min <= rth_reserve_min or self._sim_soc <= 22.0,
            },
            "drone": drone,
        }
        return snapshot

    def get_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            now = time.time()
            if (
                self._latest_hardware is not None
                and self.last_hardware_ts is not None
                and (now - self.last_hardware_ts) <= self.hardware_timeout_sec
            ):
                return self._latest_hardware

            if self.simulator_enabled:
                snap = self._generate_simulated_snapshot()
                self._history.append({
                    "timestamp": snap["timestamp"],
                    "voltage_v": snap["pack"]["voltage_v"],
                    "current_a": snap["pack"]["current_a"],
                    "power_w": snap["pack"]["power_w"],
                    "soc_pct": snap["pack"]["soc_pct"],
                    "max_temp_c": max(snap["temperatures_c"].values()),
                    "is_simulated": True,
                })
                return snap

            return {
                "connected": False,
                "source": "disconnected",
                "is_simulated": False,
                "device_id": None,
                "timestamp": now,
                "pack_spec": PACK_SPEC,
                "thresholds": asdict(self.thresholds),
                "message": "No ESP32-S3 BMS hardware connected and Simulator mode is disabled.",
            }

    def get_history(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._history)


bms_manager = BMSManager()
