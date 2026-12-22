"""ROS 2 Drone Telemetry Node (MAVROS 2 + isolated SIMULATION mode)."""

from __future__ import annotations

import math
import time

import rclpy
from geometry_msgs.msg import Vector3Stamped
from mavros_msgs.msg import HomePosition, State, VfrHud  # type: ignore
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import BatteryState, Imu, NavSatFix
from std_msgs.msg import Bool, String
from wildlife_gcs_msgs.msg import DroneTelemetry  # type: ignore


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _quat_to_euler_deg(x: float, y: float, z: float, w: float) -> tuple[float, float, float]:
    sinr = 2.0 * (w * x + y * z)
    cosr = 1.0 - 2.0 * (x * x + y * y)
    roll = math.degrees(math.atan2(sinr, cosr))
    sinp = max(-1.0, min(1.0, 2.0 * (w * y - z * x)))
    pitch = math.degrees(math.asin(sinp))
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    yaw = (math.degrees(math.atan2(siny, cosy)) + 360.0) % 360.0
    return roll, pitch, yaw


class DroneTelemetryNode(Node):
    """Publishes unified `/drone/*` telemetry topics from MAVROS 2 or isolated simulation."""

    def __init__(self) -> None:
        super().__init__("drone_telemetry_node")
        self.declare_parameter("simulation_mode", True)
        self.declare_parameter("publish_rate_hz", 5.0)
        self.declare_parameter("heartbeat_timeout_s", 5.0)
        self.declare_parameter("home_latitude", 20.7804738)
        self.declare_parameter("home_longitude", 76.6780264)

        self.sim_mode: bool = bool(self.get_parameter("simulation_mode").value)
        rate_hz = max(1.0, float(self.get_parameter("publish_rate_hz").value))
        self.hb_timeout: float = float(self.get_parameter("heartbeat_timeout_s").value)
        self.home_lat: float = float(self.get_parameter("home_latitude").value)
        self.home_lon: float = float(self.get_parameter("home_longitude").value)

        sensor_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
        )
        reliable_qos = QoSProfile(
            reliability=ReliabilityPolicy.RELIABLE,
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
        )

        # Standard & custom publishers
        self.pub_telem = self.create_publisher(DroneTelemetry, "/drone/telemetry", sensor_qos)
        self.pub_gps = self.create_publisher(NavSatFix, "/drone/gps", sensor_qos)
        self.pub_att = self.create_publisher(Vector3Stamped, "/drone/attitude", sensor_qos)
        self.pub_batt = self.create_publisher(BatteryState, "/drone/battery", sensor_qos)
        self.pub_mode = self.create_publisher(String, "/drone/flight_mode", reliable_qos)
        self.pub_conn = self.create_publisher(Bool, "/drone/connection_status", reliable_qos)

        # Internal state
        self._last_mav_ts: float = 0.0
        self._connected: bool = self.sim_mode
        self._armed: bool = self.sim_mode
        self._mode: str = "AUTO" if self.sim_mode else "UNKNOWN"
        self._lat: float = self.home_lat
        self._lon: float = self.home_lon
        self._alt: float = 65.0 if self.sim_mode else 0.0
        self._gspeed: float = 8.4 if self.sim_mode else 0.0
        self._vspeed: float = 0.0
        self._heading: float = 0.0
        self._roll: float = 0.0
        self._pitch: float = 0.0
        self._yaw: float = 0.0
        self._sats: int = 16 if self.sim_mode else 0
        self._fix: int = 3 if self.sim_mode else 0
        self._batt_v: float = 15.6 if self.sim_mode else 0.0
        self._batt_a: float = 13.5 if self.sim_mode else 0.0
        self._batt_pct: float = 85.0 if self.sim_mode else 0.0
        self._flight_start: float = time.time()
        self._sim_angle: float = 0.0

        # MAVROS 2 subscriptions (active both in real hardware and Gazebo+MAVROS SITL)
        self.create_subscription(State, "/mavros/state", self._on_state, reliable_qos)
        self.create_subscription(NavSatFix, "/mavros/global_position/global", self._on_gps, sensor_qos)
        self.create_subscription(Imu, "/mavros/imu/data", self._on_imu, sensor_qos)
        self.create_subscription(VfrHud, "/mavros/vfr_hud", self._on_vfr, sensor_qos)
        self.create_subscription(BatteryState, "/mavros/battery", self._on_batt, sensor_qos)
        self.create_subscription(HomePosition, "/mavros/home_position/home", self._on_home, reliable_qos)

        self.create_timer(1.0 / rate_hz, self._tick)
        self.get_logger().info(f"drone_telemetry_node started (simulation_mode={self.sim_mode})")

    def _on_state(self, msg: State) -> None:
        self._last_mav_ts = time.time()
        self._connected = bool(msg.connected)
        self._armed = bool(msg.armed)
        self._mode = msg.mode or "UNKNOWN"

    def _on_gps(self, msg: NavSatFix) -> None:
        self._lat = float(msg.latitude)
        self._lon = float(msg.longitude)
        self._alt = float(msg.altitude)
        self._fix = 3 if msg.status.status >= 0 else 0

    def _on_imu(self, msg: Imu) -> None:
        q = msg.orientation
        self._roll, self._pitch, self._yaw = _quat_to_euler_deg(q.x, q.y, q.z, q.w)

    def _on_vfr(self, msg: VfrHud) -> None:
        self._gspeed = float(msg.groundspeed)
        self._vspeed = float(msg.climb)
        self._heading = float(msg.heading)

    def _on_batt(self, msg: BatteryState) -> None:
        self._batt_v = float(msg.voltage)
        self._batt_a = float(abs(msg.current))
        if msg.percentage >= 0.0:
            self._batt_pct = float(msg.percentage * 100.0 if msg.percentage <= 1.0 else msg.percentage)

    def _on_home(self, msg: HomePosition) -> None:
        self.home_lat = float(msg.geo.latitude)
        self.home_lon = float(msg.geo.longitude)

    def _tick(self) -> None:
        now = time.time()
        stamp = self.get_clock().now().to_msg()
        # If no MAVROS feed and simulation_mode is True, step internal simulation telemetry
        if self.sim_mode and (now - self._last_mav_ts) > 2.0:
            self._sim_angle = (self._sim_angle + 0.015) % (2.0 * math.pi)
            self._lat = self.home_lat + 0.0012 * math.sin(self._sim_angle)
            self._lon = self.home_lon + 0.0012 * math.cos(self._sim_angle)
            self._heading = (math.degrees(self._sim_angle) + 90.0) % 360.0
            self._roll = 3.5 * math.sin(now * 0.6)
            self._pitch = -1.6 + 0.8 * math.cos(now * 0.5)
            self._yaw = self._heading
            self._connected = True
        elif not self.sim_mode:
            self._connected = (now - self._last_mav_ts) <= self.hb_timeout

        tmsg = DroneTelemetry()
        tmsg.header.stamp = stamp
        tmsg.header.frame_id = "base_link"
        tmsg.mode = "SIMULATION" if self.sim_mode else "HARDWARE"
        tmsg.simulated = self.sim_mode
        tmsg.connected = self._connected
        tmsg.armed = self._armed
        tmsg.flight_mode = self._mode
        tmsg.flight_status = "SIMULATION_PATROL" if self.sim_mode else ("ARMED" if self._armed else "DISARMED")
        tmsg.latitude = self._lat
        tmsg.longitude = self._lon
        tmsg.altitude_m = self._alt
        tmsg.relative_alt_m = self._alt
        tmsg.ground_speed_mps = self._gspeed
        tmsg.vertical_speed_mps = self._vspeed
        tmsg.heading_deg = self._heading
        tmsg.roll_deg = self._roll
        tmsg.pitch_deg = self._pitch
        tmsg.yaw_deg = self._yaw
        tmsg.gps_satellites = self._sats
        tmsg.gps_fix_type = self._fix
        tmsg.home_latitude = self.home_lat
        tmsg.home_longitude = self.home_lon
        tmsg.distance_from_home_m = _haversine_m(self.home_lat, self.home_lon, self._lat, self._lon)
        tmsg.flight_duration_s = (now - self._flight_start) if self._armed else 0.0
        tmsg.battery_voltage_v = float(self._batt_v)
        tmsg.battery_current_a = float(self._batt_a)
        tmsg.battery_percentage = float(self._batt_pct)
        self.pub_telem.publish(tmsg)

        gps = NavSatFix()
        gps.header.stamp = stamp
        gps.header.frame_id = "gps_link"
        gps.latitude = self._lat
        gps.longitude = self._lon
        gps.altitude = self._alt
        self.pub_gps.publish(gps)

        att = Vector3Stamped()
        att.header.stamp = stamp
        att.header.frame_id = "base_link"
        att.vector.x = self._roll
        att.vector.y = self._pitch
        att.vector.z = self._yaw
        self.pub_att.publish(att)

        batt = BatteryState()
        batt.header.stamp = stamp
        batt.voltage = float(self._batt_v)
        batt.current = -float(self._batt_a)
        batt.percentage = float(self._batt_pct / 100.0)
        self.pub_batt.publish(batt)

        m = String()
        m.data = self._mode
        self.pub_mode.publish(m)

        c = Bool()
        c.data = self._connected
        self.pub_conn.publish(c)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = DroneTelemetryNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
