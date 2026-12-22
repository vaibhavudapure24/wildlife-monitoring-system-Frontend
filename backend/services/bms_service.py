"""
Drone & BMS Service (4S2P 21700 14.8V/16.8V ~148Wh, ESP32-S3 BQ76930 + INA228).

Provides:
- Coulomb-counting + Li-ion OCV lookup SoC estimation
- DB persistence to BatteryTelemetry
- Protection threshold evaluation + AlertService integration
- Endurance / range / RTH reserve calculator with documented formula
- Optional MQTT telemetry subscriber
"""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from database.database import session_scope
from database.models import BatteryTelemetry
from integrations.bms import BMSManager, PACK_SPEC, bms_manager as _shared_bms_manager
from services.alert_service import alert_service
from utils.logger import get_logger

logger = get_logger(__name__)

# Single-cell 21700 Li-ion resting OCV -> SoC% piecewise lookup table
OCV_LUT: List[Tuple[float, float]] = [
    (2.80, 0.0),
    (3.00, 3.0),
    (3.25, 8.0),
    (3.45, 16.0),
    (3.58, 28.0),
    (3.68, 42.0),
    (3.76, 56.0),
    (3.85, 70.0),
    (3.96, 84.0),
    (4.08, 94.0),
    (4.20, 100.0),
]

PACK_CAPACITY_AH = PACK_SPEC["capacity_mah"] / 1000.0  # 10.0 Ah
PACK_ENERGY_WH = PACK_SPEC["energy_wh"]               # 148.0 Wh


def estimate_soc_from_voltage(mean_cell_v: float) -> float:
    """Piecewise-linear Li-ion 21700 Open-Circuit Voltage fallback SoC estimator."""
    if mean_cell_v <= OCV_LUT[0][0]:
        return 0.0
    if mean_cell_v >= OCV_LUT[-1][0]:
        return 100.0
    for (v0, s0), (v1, s1) in zip(OCV_LUT, OCV_LUT[1:]):
        if v0 <= mean_cell_v <= v1:
            frac = (mean_cell_v - v0) / (v1 - v0)
            return round(s0 + frac * (s1 - s0), 2)
    return 50.0


def estimate_soc_hybrid(
    cells_v: List[float],
    current_a: float,
    prev_soc: Optional[float] = None,
    dt_sec: Optional[float] = None,
    coulomb_mah_delta: Optional[float] = None,
) -> Tuple[float, str]:
    """
    Coulomb counting SoC estimation with voltage-lookup fallback.
    Positive current_a represents discharge current (mAh drawn from pack).
    """
    mean_cell_v = sum(cells_v) / max(len(cells_v), 1)
    ocv_soc = estimate_soc_from_voltage(mean_cell_v)

    if prev_soc is not None and coulomb_mah_delta is not None:
        delta_pct = (coulomb_mah_delta / PACK_SPEC["capacity_mah"]) * 100.0
        cc_soc = max(0.0, min(100.0, round(prev_soc - delta_pct, 2)))
        # Drift guard towards OCV curve under light load
        if abs(current_a) < 2.0:
            return round(0.85 * cc_soc + 0.15 * ocv_soc, 2), "coulomb_counting+ocv_blend"
        return cc_soc, "coulomb_counting"

    if prev_soc is not None and dt_sec is not None and dt_sec > 0:
        discharged_ah = (current_a * dt_sec) / 3600.0
        delta_pct = (discharged_ah / PACK_CAPACITY_AH) * 100.0
        cc_soc = max(0.0, min(100.0, round(prev_soc - delta_pct, 2)))
        if abs(current_a) < 2.0:
            return round(0.85 * cc_soc + 0.15 * ocv_soc, 2), "coulomb_counting+ocv_blend"
        return cc_soc, "coulomb_counting"

    return ocv_soc, "voltage_lookup"


class BMSService:
    """High-level coordinator around BMSManager with DB persistence, endurance & MQTT."""

    def __init__(self, manager: BMSManager = _shared_bms_manager) -> None:
        self.manager = manager
        self._last_hw_soc: Optional[float] = None
        self._mqtt_client: Any = None
        self._mqtt_connected: bool = False
        self._lock = threading.Lock()

    @staticmethod
    def _decorate_simulated(snapshot: Dict[str, Any]) -> Dict[str, Any]:
        is_sim = bool(snapshot.get("simulated", snapshot.get("is_simulated", False)))
        snapshot["simulated"] = is_sim
        snapshot["is_simulated"] = is_sim
        return snapshot

    def persist_snapshot(self, snapshot: Dict[str, Any]) -> Optional[int]:
        """Store a BMS telemetry reading in BatteryTelemetry table."""
        if not snapshot.get("connected"):
            return None
        pack = snapshot.get("pack", {})
        cells = list(snapshot.get("cells_v", [0.0, 0.0, 0.0, 0.0]))
        while len(cells) < 4:
            cells.append(0.0)
        temps = snapshot.get("temperatures_c", {})
        max_temp = max(temps.values()) if temps else 0.0
        try:
            with session_scope() as db:
                row = BatteryTelemetry(
                    device_id=snapshot.get("device_id", "esp32s3-bms-01"),
                    ts=dt.datetime.fromtimestamp(snapshot.get("timestamp", dt.datetime.now(dt.timezone.utc).timestamp()), tz=dt.timezone.utc),
                    pack_v=float(pack.get("voltage_v", sum(cells))),
                    cell_1_v=float(cells[0]),
                    cell_2_v=float(cells[1]),
                    cell_3_v=float(cells[2]),
                    cell_4_v=float(cells[3]),
                    current_a=float(pack.get("current_a", 0.0)),
                    power_w=float(pack.get("power_w", 0.0)),
                    temperatures_json=json.dumps(temps),
                    max_temp_c=float(max_temp),
                    soc=float(pack.get("soc_pct", 0.0)),
                    soh=float(pack.get("soh_pct", 98.0)),
                    balancing_flags_json=json.dumps(snapshot.get("balancing_channels", [])),
                    fault_flags_json=json.dumps(snapshot.get("protections", {})),
                    simulated=bool(snapshot.get("simulated", snapshot.get("is_simulated", False))),
                )
                db.add(row)
                db.flush()
                return row.id
        except Exception as exc:
            logger.warning(f"Could not persist BatteryTelemetry row: {exc}")
            return None

    def _check_and_raise_fault_alerts(self, snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
        protections = snapshot.get("protections", {})
        cells = snapshot.get("cells_v", [])
        pack = snapshot.get("pack", {})
        temps = snapshot.get("temperatures_c", {})
        device_id = snapshot.get("device_id", "esp32s3-bms-01")

        raised: List[Dict[str, Any]] = []
        fault_messages = {
            "ovp": ("battery_ovp", "critical", f"Over-voltage fault on {device_id}: max cell {max(cells) if cells else 0:.3f}V"),
            "uvp": ("battery_uvp", "critical", f"Under-voltage fault on {device_id}: min cell {min(cells) if cells else 0:.3f}V"),
            "ocp": ("battery_ocp", "critical", f"Over-current fault on {device_id}: {pack.get('current_a', 0):.2f}A"),
            "otp": ("battery_otp", "critical", f"Over-temperature fault on {device_id}: {max(temps.values()) if temps else 0:.1f}C"),
            "imbalance": ("battery_imbalance", "warning", f"Cell imbalance fault on {device_id}: delta {snapshot.get('cell_delta_v', 0):.3f}V"),
        }
        for flag, (atype, sev, msg) in fault_messages.items():
            if protections.get(flag):
                res = alert_service.raise_alert(
                    alert_type=atype,
                    severity=sev,
                    message=msg,
                    entity_key=f"{device_id}:{atype}",
                )
                if res is not None:
                    raised.append(res)
        return raised

    def ingest_hardware(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Ingest ESP32-S3 telemetry, estimate SoC if omitted, persist & alert."""
        cells_v = payload["cells_v"]
        current_a = float(payload["current_a"])
        soc_method = "device_reported"

        if payload.get("soc") is None and payload.get("soc_pct") is None:
            est_soc, soc_method = estimate_soc_hybrid(
                cells_v=cells_v,
                current_a=current_a,
                prev_soc=self._last_hw_soc,
                dt_sec=payload.get("dt_sec"),
                coulomb_mah_delta=payload.get("coulomb_mah_delta"),
            )
            payload["soc_pct"] = est_soc
        else:
            payload["soc_pct"] = float(payload.get("soc") if payload.get("soc") is not None else payload["soc_pct"])

        self._last_hw_soc = payload["soc_pct"]
        if payload.get("pack_v") is not None and payload.get("pack_voltage_v") is None:
            payload["pack_voltage_v"] = payload["pack_v"]
        if payload.get("soh") is not None and payload.get("soh_pct") is None:
            payload["soh_pct"] = payload["soh"]

        snapshot = self.manager.ingest_hardware_payload(payload)
        snapshot["soc_method"] = soc_method
        snapshot = self._decorate_simulated(snapshot)
        snapshot["record_id"] = self.persist_snapshot(snapshot)
        snapshot["alerts_triggered"] = self._check_and_raise_fault_alerts(snapshot)
        return snapshot

    def get_latest(self) -> Dict[str, Any]:
        snapshot = self.manager.get_snapshot()
        snapshot.setdefault("soc_method", "coulomb_counting_sim" if snapshot.get("is_simulated") else "device_reported")
        snapshot = self._decorate_simulated(snapshot)
        if snapshot.get("is_simulated"):
            # Keep DB time-series populated softly if simulator has active protections
            if any(snapshot.get("protections", {}).values()):
                self._check_and_raise_fault_alerts(snapshot)
        return snapshot

    def get_history(self, limit: int = 100) -> Dict[str, Any]:
        mem_history = self.manager.get_history()
        db_records: List[Dict[str, Any]] = []
        try:
            with session_scope() as db:
                rows = (
                    db.query(BatteryTelemetry)
                    .order_by(BatteryTelemetry.ts.desc())
                    .limit(limit)
                    .all()
                )
                for r in reversed(rows):
                    db_records.append(
                        {
                            "id": r.id,
                            "device_id": r.device_id,
                            "timestamp": r.ts.isoformat(),
                            "pack_v": r.pack_v,
                            "cells_v": [r.cell_1_v, r.cell_2_v, r.cell_3_v, r.cell_4_v],
                            "current_a": r.current_a,
                            "power_w": r.power_w,
                            "soc": r.soc,
                            "soh": r.soh,
                            "max_temp_c": r.max_temp_c,
                            "simulated": r.simulated,
                        }
                    )
        except Exception as exc:
            logger.warning(f"Could not read BatteryTelemetry history from DB: {exc}")

        for item in mem_history:
            item["simulated"] = bool(item.get("is_simulated", False))

        return {
            "records": db_records if db_records else mem_history[-limit:],
            "live_buffer": mem_history[-limit:],
            "simulated": bool(self.manager.simulator_enabled and self.manager._latest_hardware is None),
        }

    def estimate_endurance(
        self,
        *,
        payload_kg: float = 0.6,
        cruise_speed_mps: float = 10.0,
        wind_speed_mps: float = 0.0,
        soc_pct: Optional[float] = None,
        avg_power_w: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Compute remaining flight time, range, and Return-To-Home (RTH) reserve.

        Formula (4S2P 21700 148 Wh Li-ion pack):
        - Effective hover+cruise power (when avg_power_w is omitted):
            P_est = 165.0 + 45.0 * payload_kg + 1.8 * max(cruise_speed_mps - 8.0, 0)^2 + 3.5 * abs(wind_speed_mps)
          When avg_power_w is provided (>0), blends measured/specified draw with headwind penalty:
            P_eff = avg_power_w + 2.5 * max(wind_speed_mps, 0) + 20.0 * payload_kg
        - Remaining pack energy: E_rem = 148.0 * (soc_pct / 100.0)
        - Mandatory RTH reserve: 20.0% capacity (29.6 Wh) or minimum 8.0 minutes reserve energy
        - Net ground speed: V_gnd = max(cruise_speed_mps - 0.6 * wind_speed_mps, 2.0) m/s
        - Total flight time (min) = (E_rem / P_eff) * 60
        - Net mission time (min) = max(total_min - rth_reserve_min, 0)
        - Estimated mission range (km) = (net_mission_min * 60 * V_gnd) / 1000
        """
        latest = self.get_latest()
        sim_flag = bool(latest.get("simulated", False))
        used_soc = float(soc_pct if soc_pct is not None else latest.get("pack", {}).get("soc_pct", 80.0))
        used_soc = max(0.0, min(100.0, used_soc))

        if avg_power_w is not None and avg_power_w > 0:
            effective_power_w = float(avg_power_w) + 2.5 * max(wind_speed_mps, 0.0) + 20.0 * max(payload_kg, 0.0)
        else:
            excess_speed = max(cruise_speed_mps - 8.0, 0.0)
            effective_power_w = (
                165.0
                + 45.0 * max(payload_kg, 0.0)
                + 1.8 * (excess_speed ** 2)
                + 3.5 * abs(wind_speed_mps)
            )
        effective_power_w = max(effective_power_w, 40.0)

        remaining_wh = PACK_ENERGY_WH * (used_soc / 100.0)
        rth_reserve_wh = max(PACK_ENERGY_WH * 0.20, effective_power_w * (8.0 / 60.0))
        total_time_min = (remaining_wh / effective_power_w) * 60.0
        rth_reserve_min = (rth_reserve_wh / effective_power_w) * 60.0
        net_mission_min = max(total_time_min - rth_reserve_min, 0.0)

        net_ground_speed_mps = max(cruise_speed_mps - 0.6 * wind_speed_mps, 2.0)
        estimated_range_km = (net_mission_min * 60.0 * net_ground_speed_mps) / 1000.0

        return {
            "pack_energy_wh": PACK_ENERGY_WH,
            "soc_pct": round(used_soc, 2),
            "remaining_wh": round(remaining_wh, 2),
            "effective_power_w": round(effective_power_w, 2),
            "total_flight_time_min": round(total_time_min, 1),
            "rth_reserve_min": round(rth_reserve_min, 1),
            "rth_reserve_wh": round(rth_reserve_wh, 2),
            "net_mission_time_min": round(net_mission_min, 1),
            "estimated_range_km": round(estimated_range_km, 2),
            "net_ground_speed_mps": round(net_ground_speed_mps, 2),
            "rth_triggered": remaining_wh <= rth_reserve_wh,
            "inputs": {
                "payload_kg": payload_kg,
                "cruise_speed_mps": cruise_speed_mps,
                "wind_speed_mps": wind_speed_mps,
                "avg_power_w": avg_power_w,
            },
            "formula": "t_total_min = (148Wh * SoC/100 / P_eff) * 60; t_mission = max(t_total - t_rth, 0); range_km = t_mission * 60 * max(v_cruise - 0.6*v_wind, 2.0) / 1000",
            "simulated": sim_flag,
        }

    def update_drone_position(self, data: Dict[str, Any]) -> Dict[str, Any]:
        adapter = self.manager.drone_adapter
        adapter.telemetry["latitude"] = float(data["lat"])
        adapter.telemetry["longitude"] = float(data["lon"])
        adapter.telemetry["altitude_m"] = float(data.get("alt", adapter.telemetry.get("altitude_m", 70.0)))
        adapter.telemetry["relative_alt_m"] = float(data.get("alt", adapter.telemetry.get("relative_alt_m", 70.0)))
        adapter.telemetry["ground_speed_mps"] = float(data.get("speed", 0.0))
        if data.get("heading_deg") is not None:
            adapter.telemetry["heading_deg"] = float(data["heading_deg"])
        if data.get("flight_mode"):
            adapter.telemetry["flight_mode"] = str(data["flight_mode"])
        adapter.telemetry["last_heartbeat"] = dt.datetime.now(dt.timezone.utc).timestamp()
        return {
            "status": "updated",
            "drone": adapter.get_telemetry(),
            "mavlink_connected": adapter.is_connected,
            "simulated": bool(self.manager.simulator_enabled and self.manager._latest_hardware is None),
        }

    def start_mqtt_subscriber(self) -> None:
        broker_host = os.getenv("MQTT_BROKER_HOST")
        if not broker_host:
            logger.info("MQTT_BROKER_HOST not configured; skipping BMS MQTT subscriber startup.")
            return
        broker_port = int(os.getenv("MQTT_BROKER_PORT", "1883"))
        topic = os.getenv("MQTT_BMS_TOPIC", "wildlife/drone/bms/telemetry")
        try:
            import paho.mqtt.client as mqtt  # type: ignore

            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2) if hasattr(mqtt, "CallbackAPIVersion") else mqtt.Client()

            def on_connect(_client, _userdata, _flags, reason_code, _properties=None):
                logger.info(f"BMS MQTT connected to {broker_host}:{broker_port} (rc={reason_code}); subscribing '{topic}'")
                self._mqtt_connected = True
                _client.subscribe(topic)

            def on_message(_client, _userdata, msg):
                try:
                    payload = json.loads(msg.payload.decode("utf-8"))
                    self.ingest_hardware(payload)
                except Exception as exc:
                    logger.error(f"Invalid MQTT BMS payload ignored: {exc}")

            client.on_connect = on_connect
            client.on_message = on_message
            client.connect_async(broker_host, broker_port, keepalive=60)
            client.loop_start()
            self._mqtt_client = client
        except Exception as exc:
            logger.warning(f"Failed to start BMS MQTT subscriber ({broker_host}:{broker_port}): {exc}")

    def stop_mqtt_subscriber(self) -> None:
        if self._mqtt_client is not None:
            try:
                self._mqtt_client.loop_stop()
                self._mqtt_client.disconnect()
            except Exception as exc:
                logger.warning(f"Error closing MQTT subscriber: {exc}")
            self._mqtt_client = None
            self._mqtt_connected = False


bms_service = BMSService()
