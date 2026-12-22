"""ROS 2 4S2P Battery Monitor Node (ESP32 Serial/UART + MAVROS fallback + Simulation)."""

from __future__ import annotations

import json
import time
from typing import Any, List, Optional

import rclpy
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import BatteryState
from wildlife_gcs_msgs.msg import Battery4S2P  # type: ignore


class BatteryMonitorNode(Node):
    """Monitors custom 4S2P (14.4V/16.8V, 10Ah, 144Wh) battery without fabricating cell data."""

    def __init__(self) -> None:
        super().__init__("battery_monitor_node")
        self.declare_parameter("simulation_mode", True)
        self.declare_parameter("serial_port", "/dev/ttyACM0")
        self.declare_parameter("serial_baud", 115200)
        self.declare_parameter("energy_wh", 144.0)
        self.declare_parameter("capacity_ah", 10.0)
        self.declare_parameter("low_battery_pct", 30.0)
        self.declare_parameter("critical_battery_pct", 18.0)

        self.sim_mode = bool(self.get_parameter("simulation_mode").value)
        self.serial_port = str(self.get_parameter("serial_port").value)
        self.serial_baud = int(self.get_parameter("serial_baud").value)
        self.energy_wh = float(self.get_parameter("energy_wh").value)
        self.capacity_ah = float(self.get_parameter("capacity_ah").value)
        self.low_pct = float(self.get_parameter("low_battery_pct").value)
        self.crit_pct = float(self.get_parameter("critical_battery_pct").value)

        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST, depth=10)
        self.pub_bms = self.create_publisher(Battery4S2P, "/battery/status", qos)
        self.create_subscription(BatteryState, "/mavros/battery", self._on_mav_batt, qos)

        self._serial: Any = None
        self._last_hw_ts: float = 0.0
        self._voltage_v: float = 15.65 if self.sim_mode else 0.0
        self._current_a: float = 13.2 if self.sim_mode else 0.0
        self._soc_pct: float = 84.0 if self.sim_mode else 0.0
        self._temp_c: float = 34.0 if self.sim_mode else 0.0
        self._cells_v: List[float] = [3.91, 3.91, 3.92, 3.91] if self.sim_mode else []
        self._source: str = "simulation" if self.sim_mode else "disconnected"

        if not self.sim_mode:
            self._open_serial()

        self.create_timer(1.0, self._tick)

    def _open_serial(self) -> None:
        try:
            import serial  # type: ignore

            self._serial = serial.Serial(self.serial_port, baudrate=self.serial_baud, timeout=0.2)
            self.get_logger().info(f"Opened ESP32 BMS serial port {self.serial_port} @ {self.serial_baud}")
        except Exception as exc:
            self.get_logger().warning(f"ESP32 serial unavailable ({self.serial_port}): {exc}")

    def _on_mav_batt(self, msg: BatteryState) -> None:
        if (time.time() - self._last_hw_ts) < 3.0 and self._source == "esp32_serial":
            return  # Prefer higher-detail ESP32 BMS when live
        self._voltage_v = float(msg.voltage)
        self._current_a = float(abs(msg.current))
        if msg.percentage >= 0.0:
            self._soc_pct = float(msg.percentage * 100.0 if msg.percentage <= 1.0 else msg.percentage)
        # Never fabricate cells if MAVLink didn't provide valid cell voltages
        valid_cells = [float(c) for c in (msg.cell_voltage or []) if 2.0 <= c <= 4.5]
        self._cells_v = valid_cells
        self._source = "mavlink"
        self._last_hw_ts = time.time()

    def _poll_serial(self) -> None:
        if self._serial is None:
            return
        try:
            raw = self._serial.readline().decode("utf-8", errors="ignore").strip()
            if not raw:
                return
            data = json.loads(raw)
            self._voltage_v = float(data.get("pack_v", self._voltage_v))
            self._current_a = float(data.get("current_a", self._current_a))
            if "soc" in data:
                self._soc_pct = float(data["soc"])
            temps = data.get("temperatures") or []
            if isinstance(temps, list) and temps:
                self._temp_c = float(max(temps))
            cells = data.get("cells_v") or data.get("cell_voltages") or []
            self._cells_v = [float(c) for c in cells if 2.0 <= float(c) <= 4.5]
            self._source = "esp32_serial"
            self._last_hw_ts = time.time()
        except Exception:
            pass

    def _tick(self) -> None:
        self._poll_serial()
        now = time.time()
        if self.sim_mode and (now - self._last_hw_ts) > 2.0:
            self._soc_pct = max(5.0, self._soc_pct - 0.01)
            self._voltage_v = round(12.0 + 4.8 * (self._soc_pct / 100.0), 3)
            c = round(self._voltage_v / 4.0, 3)
            self._cells_v = [c, c, c, c]
            self._source = "simulation"

        rem_wh = self.energy_wh * (self._soc_pct / 100.0)
        rem_ah = self.capacity_ah * (self._soc_pct / 100.0)
        power_w = self._voltage_v * self._current_a
        eff_w = power_w if power_w > 30.0 else 165.0
        est_min = (rem_wh / eff_w) * 60.0

        msg = Battery4S2P()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "battery_4s2p"
        msg.simulated = self._source == "simulation"
        msg.source = self._source
        msg.pack_voltage_v = float(self._voltage_v)
        msg.current_a = float(self._current_a)
        msg.power_w = float(power_w)
        msg.soc_percentage = float(self._soc_pct)
        msg.remaining_capacity_ah = float(rem_ah)
        msg.remaining_energy_wh = float(rem_wh)
        msg.temperature_c = float(self._temp_c)
        msg.cell_voltages_v = [float(c) for c in self._cells_v]
        msg.cell_telemetry_available = len(self._cells_v) > 0
        msg.estimated_flight_time_min = float(est_min)
        msg.low_battery_warning = self._soc_pct <= self.low_pct
        msg.critical_battery_warning = self._soc_pct <= self.crit_pct
        msg.charging_status = "CHARGING" if self._current_a < -0.2 else ("DISCHARGING" if self._current_a > 0.2 else "IDLE")
        self.pub_bms.publish(msg)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = BatteryMonitorNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
