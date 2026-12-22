"""ROS 2 Drone Control Node with MAVROS 2 service bridge and strict simulation/hardware isolation."""

from __future__ import annotations

import rclpy
from mavros_msgs.srv import CommandBool, CommandTOL, SetMode  # type: ignore
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from wildlife_gcs_msgs.msg import DroneTelemetry  # type: ignore
from wildlife_gcs_msgs.srv import DroneCommand  # type: ignore

CRITICAL_ACTIONS = {"ARM", "TAKEOFF", "LAND", "RTL", "SET_MODE", "MISSION_START", "MISSION_CANCEL"}


class DroneControlNode(Node):
    """Validates operator commands before calling MAVROS 2 services."""

    def __init__(self) -> None:
        super().__init__("drone_control_node")
        self.declare_parameter("simulation_mode", True)
        self.declare_parameter("hardware_control_enabled", False)
        self.declare_parameter("min_altitude_m", 5.0)
        self.declare_parameter("max_altitude_m", 120.0)
        self.declare_parameter("max_distance_home_m", 1500.0)
        self.declare_parameter("service_timeout_s", 4.0)

        self.sim_mode: bool = bool(self.get_parameter("simulation_mode").value)
        self.hw_enabled: bool = bool(self.get_parameter("hardware_control_enabled").value)
        self.min_alt: float = float(self.get_parameter("min_altitude_m").value)
        self.max_alt: float = float(self.get_parameter("max_altitude_m").value)
        self.max_dist: float = float(self.get_parameter("max_distance_home_m").value)
        self.timeout_s: float = float(self.get_parameter("service_timeout_s").value)

        self._latest_telem: DroneTelemetry | None = None
        sensor_qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST, depth=5)
        self.create_subscription(DroneTelemetry, "/drone/telemetry", self._on_telem, sensor_qos)

        self.arm_client = self.create_client(CommandBool, "/mavros/cmd/arming")
        self.mode_client = self.create_client(SetMode, "/mavros/set_mode")
        self.takeoff_client = self.create_client(CommandTOL, "/mavros/cmd/takeoff")
        self.land_client = self.create_client(CommandTOL, "/mavros/cmd/land")

        self.srv = self.create_service(DroneCommand, "/drone/command", self._handle_command)
        self.get_logger().info(f"drone_control_node ready (simulation_mode={self.sim_mode}, hw_enabled={self.hw_enabled})")

    def _on_telem(self, msg: DroneTelemetry) -> None:
        self._latest_telem = msg

    def _call_sync(self, client, req):
        if not client.wait_for_service(timeout_sec=self.timeout_s):
            return None, "MAVROS service unavailable (timeout)."
        fut = client.call_async(req)
        rclpy.spin_until_future_complete(self, fut, timeout_sec=self.timeout_s)
        if not fut.done() or fut.result() is None:
            return None, "MAVROS service call timed out."
        return fut.result(), "OK"

    def _handle_command(self, request: DroneCommand.Request, response: DroneCommand.Response) -> DroneCommand.Response:
        cmd = (request.command or "").upper().strip()
        telem = self._latest_telem
        if telem is None or not telem.connected:
            response.accepted = False
            response.execution_mode = "BLOCKED"
            response.message = "Telemetry disconnected; refusing command."
            return response

        if cmd in CRITICAL_ACTIONS and not request.confirmed:
            response.accepted = False
            response.execution_mode = "BLOCKED"
            response.message = f"Confirmation required for critical command '{cmd}'."
            return response

        if cmd == "TAKEOFF" and (request.altitude_m < self.min_alt or request.altitude_m > self.max_alt):
            response.accepted = False
            response.execution_mode = "BLOCKED"
            response.message = f"Takeoff altitude {request.altitude_m}m outside [{self.min_alt}, {self.max_alt}]m."
            return response

        if cmd not in {"RTL", "LAND", "DISARM"} and telem.distance_from_home_m > self.max_dist:
            response.accepted = False
            response.execution_mode = "BLOCKED"
            response.message = f"Distance from home ({telem.distance_from_home_m:.1f}m) exceeds geofence limit."
            return response

        # Strict simulation isolation: NEVER send real MAVROS hardware commands in simulation mode
        if self.sim_mode or telem.simulated:
            if not request.allow_simulation:
                response.accepted = False
                response.execution_mode = "BLOCKED"
                response.message = "Blocked: cannot execute real flight command in SIMULATION mode."
                return response
            response.accepted = True
            response.execution_mode = "SIMULATION"
            response.message = f"SIMULATION ONLY: Executed {cmd} virtually (no MAVROS hardware call)."
            return response

        if not self.hw_enabled:
            response.accepted = False
            response.execution_mode = "BLOCKED"
            response.message = "Hardware control parameter `hardware_control_enabled` is false."
            return response

        # Dispatch real MAVROS 2 services
        if cmd in {"ARM", "DISARM"}:
            req = CommandBool.Request()
            req.value = cmd == "ARM"
            res, err = self._call_sync(self.arm_client, req)
            response.accepted = bool(res and res.success)
            response.execution_mode = "HARDWARE"
            response.message = f"MAVROS arm={req.value}: {err if not res else res.result}"
            return response

        if cmd == "TAKEOFF":
            req = CommandTOL.Request()
            req.altitude = float(request.altitude_m)
            res, err = self._call_sync(self.takeoff_client, req)
            response.accepted = bool(res and res.success)
            response.execution_mode = "HARDWARE"
            response.message = f"MAVROS takeoff: {err if not res else res.result}"
            return response

        if cmd == "LAND":
            req = CommandTOL.Request()
            res, err = self._call_sync(self.land_client, req)
            response.accepted = bool(res and res.success)
            response.execution_mode = "HARDWARE"
            response.message = f"MAVROS land: {err if not res else res.result}"
            return response

        mode_map = {
            "RTL": "RTL",
            "HOLD": "LOITER",
            "MISSION_START": "AUTO",
            "MISSION_PAUSE": "LOITER",
            "MISSION_CANCEL": "RTL",
            "SET_MODE": (request.flight_mode or "GUIDED").upper(),
        }
        if cmd in mode_map:
            req = SetMode.Request()
            req.custom_mode = mode_map[cmd]
            res, err = self._call_sync(self.mode_client, req)
            response.accepted = bool(res and res.mode_sent)
            response.execution_mode = "HARDWARE"
            response.message = f"MAVROS set_mode={req.custom_mode}: {err if not res else res.mode_sent}"
            return response

        response.accepted = False
        response.execution_mode = "BLOCKED"
        response.message = f"Unknown command '{cmd}'."
        return response


def main(args=None) -> None:
    rclpy.init(args=args)
    node = DroneControlNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
