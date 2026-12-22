"""Publishes nav_msgs/Path trajectory + home & camera FOV markers for RViz2."""

from __future__ import annotations

import rclpy
from geometry_msgs.msg import Point, PoseStamped
from nav_msgs.msg import Path
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from visualization_msgs.msg import Marker, MarkerArray


class DroneMappingNode(Node):
    def __init__(self) -> None:
        super().__init__("drone_mapping_node")
        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST, depth=10)
        self.pub_path = self.create_publisher(Path, "/drone/flight_path", qos)
        self.pub_markers = self.create_publisher(MarkerArray, "/drone/markers", qos)
        self._path = Path()
        self._path.header.frame_id = "map"
        self.create_subscription(PoseStamped, "/drone/local_pose", self._on_pose, qos)

    def _on_pose(self, msg: PoseStamped) -> None:
        stamp = self.get_clock().now().to_msg()
        self._path.header.stamp = stamp
        self._path.poses.append(msg)
        if len(self._path.poses) > 400:
            self._path.poses = self._path.poses[-400:]
        self.pub_path.publish(self._path)

        home_mk = Marker()
        home_mk.header.stamp = stamp
        home_mk.header.frame_id = "map"
        home_mk.ns = "home"
        home_mk.id = 1
        home_mk.type = Marker.CYLINDER
        home_mk.scale.x = home_mk.scale.y = 1.6
        home_mk.scale.z = 0.2
        home_mk.color.b, home_mk.color.a = 1.0, 0.85

        fov_mk = Marker()
        fov_mk.header.stamp = stamp
        fov_mk.header.frame_id = "camera_optical_frame"
        fov_mk.ns = "camera_fov"
        fov_mk.id = 2
        fov_mk.type = Marker.LINE_LIST
        fov_mk.scale.x = 0.05
        fov_mk.color.g, fov_mk.color.a = 0.9, 0.8
        p0 = Point(x=0.0, y=0.0, z=0.0)
        corners = [
            Point(x=6.0, y=3.0, z=-6.0),
            Point(x=6.0, y=-3.0, z=-6.0),
            Point(x=6.0, y=-3.0, z=3.0),
            Point(x=6.0, y=3.0, z=3.0),
        ]
        for c in corners:
            fov_mk.points.extend([p0, c])
        self.pub_markers.publish(MarkerArray(markers=[home_mk, fov_mk]))


def main(args=None) -> None:
    rclpy.init(args=args)
    node = DroneMappingNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
