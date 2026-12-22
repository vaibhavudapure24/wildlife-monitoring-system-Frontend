"""ROS 2 AI Wildlife Detection Node bridging /camera/image_raw to existing backend /detect."""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.request
import uuid

import cv2
import numpy as np
import rclpy
from cv_bridge import CvBridge  # type: ignore
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image, NavSatFix
from std_msgs.msg import String
from visualization_msgs.msg import Marker, MarkerArray
from wildlife_gcs_msgs.msg import WildlifeDetection  # type: ignore

EXCLUDED_NON_WILDLIFE = {
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "chair", "couch", "bed", "dining table", "laptop", "cell phone", "tv",
}


class WildlifeDetectionNode(Node):
    """Forwards UAV camera frames to existing YOLO `/detect` endpoint (no duplicate model)."""

    def __init__(self) -> None:
        super().__init__("wildlife_detection_node")
        self.declare_parameter("backend_detect_url", os.getenv("WILDLIFE_BACKEND_DETECT_URL", "http://host.docker.internal:8000/detect"))
        self.declare_parameter("api_key", os.getenv("API_SECRET_KEY", ""))
        self.declare_parameter("confidence_threshold", 0.35)
        self.declare_parameter("inference_interval_s", 0.5)
        self.declare_parameter("camera_id", "ros2_uav_cam")

        self.detect_url = str(self.get_parameter("backend_detect_url").value)
        self.api_key = str(self.get_parameter("api_key").value)
        self.conf = float(self.get_parameter("confidence_threshold").value)
        self.interval = float(self.get_parameter("inference_interval_s").value)
        self.camera_id = str(self.get_parameter("camera_id").value)

        self.bridge = CvBridge()
        self._last_infer = 0.0
        self._gps = (0.0, 0.0, 0.0)
        self._marker_id = 1

        sensor_qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST, depth=5)
        rel_qos = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, history=HistoryPolicy.KEEP_LAST, depth=10)

        self.pub_det = self.create_publisher(WildlifeDetection, "/wildlife/detections", rel_qos)
        self.pub_img = self.create_publisher(Image, "/wildlife/annotated_image", sensor_qos)
        self.pub_markers = self.create_publisher(MarkerArray, "/wildlife/detection_markers", rel_qos)
        self.pub_events = self.create_publisher(String, "/wildlife/detection_events", rel_qos)

        self.create_subscription(NavSatFix, "/drone/gps", self._on_gps, sensor_qos)
        self.create_subscription(Image, "/camera/image_raw", self._on_image, sensor_qos)

    def _on_gps(self, msg: NavSatFix) -> None:
        self._gps = (float(msg.latitude), float(msg.longitude), float(msg.altitude))

    def _call_backend_detect(self, jpg_bytes: bytes) -> dict:
        boundary = f"----ros2wildlife{uuid.uuid4().hex}"
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="frame.jpg"\r\n'
            f"Content-Type: image/jpeg\r\n\r\n"
        ).encode("utf-8") + jpg_bytes + (
            f"\r\n--{boundary}\r\n"
            f'Content-Disposition: form-data; name="camera_id"\r\n\r\n{self.camera_id}\r\n'
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="conf"\r\n\r\n{self.conf}\r\n'
            f"--{boundary}--\r\n"
        ).encode("utf-8")

        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        req = urllib.request.Request(self.detect_url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _on_image(self, msg: Image) -> None:
        now = time.time()
        if (now - self._last_infer) < self.interval:
            return
        self._last_infer = now
        try:
            cv_img = self.bridge.imgmsg_to_cv2(msg, desired_encoding="bgr8")
            ok, enc = cv2.imencode(".jpg", cv_img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
            if not ok:
                return
            res = self._call_backend_detect(enc.tobytes())
        except Exception as exc:
            self.get_logger().debug(f"Backend /detect unavailable: {exc}")
            return

        dets = [
            d for d in (res.get("detections") or [])
            if str(d.get("species", "")).strip().lower() not in EXCLUDED_NON_WILDLIFE
        ]
        stamp = self.get_clock().now().to_msg()
        markers = MarkerArray()

        for d in dets:
            wmsg = WildlifeDetection()
            wmsg.header.stamp = stamp
            wmsg.header.frame_id = "camera_optical_frame"
            wmsg.species = str(d.get("species", "wildlife"))
            wmsg.confidence = float(d.get("confidence", 0.0))
            bbox = d.get("bbox") or [0.0, 0.0, 0.0, 0.0]
            wmsg.bbox_xyxy = [float(x) for x in bbox[:4]]
            wmsg.gps_lat, wmsg.gps_lon, wmsg.gps_alt_m = self._gps
            wmsg.camera_id = self.camera_id
            wmsg.simulated = False
            self.pub_det.publish(wmsg)

            mk = Marker()
            mk.header.stamp = stamp
            mk.header.frame_id = "map"
            mk.ns = "wildlife_detections"
            mk.id = self._marker_id
            self._marker_id += 1
            mk.type = Marker.SPHERE
            mk.action = Marker.ADD
            mk.pose.position.x = 2.0
            mk.pose.position.y = float((self._marker_id % 5) - 2)
            mk.pose.position.z = 0.5
            mk.scale.x = mk.scale.y = mk.scale.z = 0.8
            mk.color.r, mk.color.g, mk.color.b, mk.color.a = 1.0, 0.25, 0.2, 0.9
            markers.markers.append(mk)

        if markers.markers:
            self.pub_markers.publish(markers)
            ev = String()
            ev.data = json.dumps({"timestamp": now, "gps": self._gps, "detections": dets})
            self.pub_events.publish(ev)

        b64 = res.get("annotated_image_base64")
        if b64:
            try:
                raw = base64.b64decode(b64.split(",")[-1])
                arr = np.frombuffer(raw, np.uint8)
                ann = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if ann is not None:
                    out_msg = self.bridge.cv2_to_imgmsg(ann, encoding="bgr8")
                    out_msg.header.stamp = stamp
                    out_msg.header.frame_id = "camera_optical_frame"
                    self.pub_img.publish(out_msg)
            except Exception:
                pass


def main(args=None) -> None:
    rclpy.init(args=args)
    node = WildlifeDetectionNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
