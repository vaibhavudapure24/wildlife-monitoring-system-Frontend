"""ROS 2 Mission Planner Node with altitude, geofence, waypoint limit, and battery endurance checks."""

from __future__ import annotations

import math

import rclpy
from mavros_msgs.msg import Waypoint  # type: ignore
from mavros_msgs.srv import WaypointPush  # type: ignore
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from wildlife_gcs_msgs.msg import Battery4S2P, DroneTelemetry  # type: ignore
from wildlife_gcs_msgs.srv import MissionUpload  # type: ignore


def _dist_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


class MissionPlannerNode(Node):
    """Validates and uploads autonomous waypoint missions."""

    def __init__(self) -> None:
        super().__init__("drone_mission_planner_node")
        self.declare_parameter("simulation_mode", True)
        self.declare_parameter("min_altitude_m", 5.0)
        self.declare_parameter("max_altitude_m", 120.0)
        self.declare_parameter("max_distance_home_m", 1500.0)
        self.declare_parameter("max_waypoints", 100)

        self.sim_mode = bool(self.get_parameter("simulation_mode").value)
        self.min_alt = float(self.get_parameter("min_altitude_m").value)
        self.max_alt = float(self.get_parameter("max_altitude_m").value)
        self.max_dist = float(self.get_parameter("max_distance_home_m").value)
        self.max_wps = int(self.get_parameter("max_waypoints").value)

        self._telem: DroneTelemetry | None = None
        self._batt: Battery4S2P | None = None
        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST, depth=5)
        self.create_subscription(DroneTelemetry, "/drone/telemetry", lambda m: setattr(self, "_telem", m), qos)
        self.create_subscription(Battery4S2P, "/battery/status", lambda m: setattr(self, "_batt", m), qos)

        self.push_client = self.create_client(WaypointPush, "/mavros/mission/push")
        self.create_service(MissionUpload, "/drone/mission/upload", self._handle_upload)

    def _handle_upload(self, req: MissionUpload.Request, res: MissionUpload.Response) -> MissionUpload.Response:
        n = len(req.latitudes)
        if n == 0 or n > self.max_wps or len(req.longitudes) != n:
            res.accepted = False
            res.waypoint_count = 0
            res.message = f"Invalid waypoint count ({n}); allowed 1..{self.max_wps}."
            return res

        home_lat = self._telem.home_latitude if self._telem else req.latitudes[0]
        home_lon = self._telem.home_longitude if self._telem else req.longitudes[0]
        total_dist = 0.0
        total_time_s = 0.0
        prev_lat, prev_lon = home_lat, home_lon

        for i in range(n):
            alt = float(req.altitudes_m[i]) if i < len(req.altitudes_m) else 50.0
            spd = max(1.0, float(req.speeds_mps[i]) if i < len(req.speeds_mps) else 8.0)
            if alt < self.min_alt or alt > self.max_alt:
                res.accepted = False
                res.message = f"Waypoint {i+1} altitude {alt}m outside [{self.min_alt}, {self.max_alt}]m."
                return res
            d_home = _dist_m(home_lat, home_lon, req.latitudes[i], req.longitudes[i])
            if d_home > self.max_dist:
                res.accepted = False
                res.message = f"Waypoint {i+1} is {d_home:.0f}m from home (limit {self.max_dist:.0f}m)."
                return res
            seg = _dist_m(prev_lat, prev_lon, req.latitudes[i], req.longitudes[i])
            total_dist += seg
            total_time_s += seg / spd
            prev_lat, prev_lon = req.latitudes[i], req.longitudes[i]

        if req.rtl_on_complete:
            back = _dist_m(prev_lat, prev_lon, home_lat, home_lon)
            total_dist += back
            total_time_s += back / 8.0

        # Battery endurance pre-check (keep 20% RTH safety margin)
        if self._batt and self._batt.estimated_flight_time_min > 0:
            needed_min = total_time_s / 60.0
            if needed_min > self._batt.estimated_flight_time_min * 0.8:
                res.accepted = False
                res.message = (
                    f"Mission duration ({needed_min:.1f} min) exceeds 80% of 4S2P endurance "
                    f"({self._batt.estimated_flight_time_min:.1f} min)."
                )
                return res

        if self.sim_mode:
            res.accepted = True
            res.waypoint_count = n
            res.message = f"SIMULATION: Validated & loaded {n} waypoints ({total_dist:.0f}m)."
            return res

        if not self.push_client.wait_for_service(timeout_sec=3.0):
            res.accepted = False
            res.message = "MAVROS /mavros/mission/push service unavailable."
            return res

        push_req = WaypointPush.Request()
        for i in range(n):
            wp = Waypoint()
            wp.frame = Waypoint.FRAME_GLOBAL_REL_ALT
            wp.command = 16  # MAV_CMD_NAV_WAYPOINT
            wp.is_current = i == 0
            wp.autocontinue = True
            wp.x_lat = float(req.latitudes[i])
            wp.y_long = float(req.longitudes[i])
            wp.z_alt = float(req.altitudes_m[i]) if i < len(req.altitudes_m) else 50.0
            push_req.waypoints.append(wp)

        fut = self.push_client.call_async(push_req)
        rclpy.spin_until_future_complete(self, fut, timeout_sec=5.0)
        if fut.done() and fut.result() and fut.result().success:
            res.accepted = True
            res.waypoint_count = n
            res.message = f"MAVROS: Uploaded {n} waypoints ({total_dist:.0f}m)."
        else:
            res.accepted = False
            res.message = "MAVROS mission upload failed."
        return res


def main(args=None) -> None:
    rclpy.init(args=args)
    node = MissionPlannerNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
