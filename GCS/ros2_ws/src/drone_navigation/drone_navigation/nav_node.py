"""ROS 2 GeographicLib ENU Frame Converter & TF2 Broadcaster."""

from __future__ import annotations

import math

import rclpy
from geographiclib.geodesic import Geodesic  # type: ignore
from geometry_msgs.msg import PoseStamped, TransformStamped
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster  # type: ignore
from wildlife_gcs_msgs.msg import DroneTelemetry  # type: ignore


def _euler_to_quat(roll_deg: float, pitch_deg: float, yaw_deg: float) -> tuple[float, float, float, float]:
    r, p, y = math.radians(roll_deg), math.radians(pitch_deg), math.radians(yaw_deg)
    cy, sy = math.cos(y * 0.5), math.sin(y * 0.5)
    cp, sp = math.cos(p * 0.5), math.sin(p * 0.5)
    cr, sr = math.cos(r * 0.5), math.sin(r * 0.5)
    return (
        sr * cp * cy - cr * sp * sy,
        cr * sp * cy + sr * cp * sy,
        cr * cp * sy - sr * sp * cy,
        cr * cp * cy + sr * sp * sy,
    )


class DroneNavigationNode(Node):
    """Broadcasts ENU TF2 tree (`map -> odom -> base_link`) and local `PoseStamped`."""

    def __init__(self) -> None:
        super().__init__("drone_navigation_node")
        self.tf_broadcaster = TransformBroadcaster(self)
        self.static_tf = StaticTransformBroadcaster(self)
        self._publish_static_frames()

        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST, depth=10)
        self.pub_pose = self.create_publisher(PoseStamped, "/drone/local_pose", qos)
        self.create_subscription(DroneTelemetry, "/drone/telemetry", self._on_telem, qos)

    def _publish_static_frames(self) -> None:
        stamp = self.get_clock().now().to_msg()
        map_to_odom = TransformStamped()
        map_to_odom.header.stamp = stamp
        map_to_odom.header.frame_id = "map"
        map_to_odom.child_frame_id = "odom"
        map_to_odom.transform.rotation.w = 1.0

        base_to_cam = TransformStamped()
        base_to_cam.header.stamp = stamp
        base_to_cam.header.frame_id = "base_link"
        base_to_cam.child_frame_id = "camera_optical_frame"
        base_to_cam.transform.translation.x = 0.12
        base_to_cam.transform.translation.z = -0.08
        base_to_cam.transform.rotation.w = 1.0

        self.static_tf.sendTransform([map_to_odom, base_to_cam])

    def _on_telem(self, msg: DroneTelemetry) -> None:
        if msg.latitude == 0.0 and msg.longitude == 0.0:
            return
        inv = Geodesic.WGS84.Inverse(msg.home_latitude, msg.home_longitude, msg.latitude, msg.longitude)
        az = math.radians(inv["azi1"])
        dist = float(inv["s12"])
        east_x = dist * math.sin(az)
        north_y = dist * math.cos(az)
        up_z = float(msg.relative_alt_m)

        # ENU heading conversion (0 deg North -> 90 deg East/CCW ENU)
        enu_yaw = (90.0 - msg.yaw_deg) % 360.0
        qx, qy, qz, qw = _euler_to_quat(msg.roll_deg, msg.pitch_deg, enu_yaw)
        stamp = self.get_clock().now().to_msg()

        tf = TransformStamped()
        tf.header.stamp = stamp
        tf.header.frame_id = "odom"
        tf.child_frame_id = "base_link"
        tf.transform.translation.x = east_x
        tf.transform.translation.y = north_y
        tf.transform.translation.z = up_z
        tf.transform.rotation.x, tf.transform.rotation.y, tf.transform.rotation.z, tf.transform.rotation.w = qx, qy, qz, qw
        self.tf_broadcaster.sendTransform(tf)

        pose = PoseStamped()
        pose.header.stamp = stamp
        pose.header.frame_id = "map"
        pose.pose.position.x = east_x
        pose.pose.position.y = north_y
        pose.pose.position.z = up_z
        pose.pose.orientation.x, pose.pose.orientation.y, pose.pose.orientation.z, pose.pose.orientation.w = qx, qy, qz, qw
        self.pub_pose.publish(pose)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = DroneNavigationNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
