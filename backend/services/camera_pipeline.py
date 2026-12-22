"""
Camera Pipeline, Model Registry, Persistent ByteTrack, Behavior & Anomaly Coordinator.

Runs background worker threads per camera (`capture -> detect -> track -> behavior
-> anomaly -> geofence -> DB -> WebSocket broadcast`) with:
- Shared thread-safe YOLO inference lock
- Bounded frame queues (drop-oldest on backpressure)
- Configurable frame skipping
- Auto-reconnect on stream failures
- Graceful shutdown hooks
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import queue
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from anomaly.anomaly_detector import AnomalyDetector
from api.websocket import detection_ws_manager
from behavior.behavior_classifier import BehaviorClassifier
from database import crud
from database.database import session_scope
from database.models import Alert, AnomalyEvent, BehaviorRecord, Camera, CameraType, Geofence
from detection.detector import BaseDetector, DetectionResult, get_detector
from services.alert_service import alert_service
from tracking.bytetrack_tracker import ByteTrackTracker
from tracking.speed_estimator import SpeedEstimator
from utils.config_loader import load_config, resolve_path
from utils.image import draw_bounding_box, get_color_for_id
from utils.logger import get_logger
from utils.video_sources import (
    BaseVideoSource,
    DroneSource,
    IPCameraSource,
    ImageFolderSource,
    RTSPSource,
    USBCameraSource,
    VideoFileSource,
    VideoSourceType,
)

logger = get_logger(__name__)


def _build_video_source(source_type: str, uri: str, fps: float = 30.0) -> BaseVideoSource:
    st = source_type.lower()
    if st == VideoSourceType.USB.value:
        idx = int(uri) if str(uri).isdigit() else 0
        return USBCameraSource(idx, target_fps=fps)
    if st == VideoSourceType.RTSP.value:
        return RTSPSource(uri)
    if st == VideoSourceType.IP_CAMERA.value:
        return IPCameraSource(uri)
    if st == VideoSourceType.DRONE.value:
        return DroneSource(uri)
    if st == VideoSourceType.VIDEO_FILE.value:
        return VideoFileSource(uri, loop=True)
    if st == VideoSourceType.IMAGE_FOLDER.value:
        return ImageFolderSource(uri, target_fps=max(1.0, fps))
    return RTSPSource(uri)


def _point_in_polygon(lat: float, lon: float, polygon: List[List[float]]) -> bool:
    """Ray-casting point-in-polygon check."""
    if len(polygon) < 3:
        return True
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        xi, yi = polygon[i][0], polygon[i][1]
        xj, yj = polygon[j][0], polygon[j][1]
        intersect = ((yi > lon) != (yj > lon)) and (
            lat < (xj - xi) * (lon - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersect:
            inside = not inside
        j = i
    return inside


class CameraWorker:
    """Managed two-stage bounded-queue worker (capture -> AI pipeline) for one camera."""

    def __init__(
        self,
        *,
        camera_id: str,
        source_type: str,
        uri: str,
        fps: float = 30.0,
        frame_skip: int = 2,
        meters_per_pixel: float = 0.05,
        confidence_threshold: float = 0.40,
        manager: "CameraPipelineManager",
    ) -> None:
        self.camera_id = camera_id
        self.source_type = source_type
        self.uri = uri
        self.fps = fps if fps > 0 else 30.0
        self.frame_skip = max(1, int(frame_skip))
        self.meters_per_pixel = meters_per_pixel
        self.confidence_threshold = confidence_threshold
        self.manager = manager

        self._stop_event = threading.Event()
        self._frame_queue: queue.Queue = queue.Queue(maxsize=1)
        self._capture_thread: Optional[threading.Thread] = None
        self._process_thread: Optional[threading.Thread] = None
        self._tracker = ByteTrackTracker(frame_rate=int(self.fps))
        self._speed_estimator = SpeedEstimator(meters_per_pixel=meters_per_pixel, fps=self.fps)
        self._track_stats: Dict[int, Dict[str, Any]] = {}

        self.status: str = "starting"
        self.last_error: Optional[str] = None
        self.frames_processed: int = 0
        self.last_frame_ts: Optional[float] = None
        self.measured_fps: float = 0.0
        self.frame_seq: int = 0
        self._latest_jpeg: Optional[bytes] = None
        self._latest_raw_frame: Optional[np.ndarray] = None
        self._latest_detections: List[Dict[str, Any]] = []
        self._jpeg_lock = threading.Lock()
        self._frame_cond = threading.Condition(self._jpeg_lock)

    def start(self) -> None:
        self._stop_event.clear()
        self.status = "running"
        self._capture_thread = threading.Thread(
            target=self._capture_loop, name=f"cap-{self.camera_id}", daemon=True
        )
        self._process_thread = threading.Thread(
            target=self._process_loop, name=f"proc-{self.camera_id}", daemon=True
        )
        self._capture_thread.start()
        self._process_thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._capture_thread and self._capture_thread.is_alive():
            self._capture_thread.join(timeout=timeout)
        if self._process_thread and self._process_thread.is_alive():
            self._process_thread.join(timeout=timeout)
        self.status = "stopped"

    def get_latest_jpeg(self) -> Optional[bytes]:
        with self._jpeg_lock:
            return self._latest_jpeg

    def get_latest_frame_packet(self) -> Tuple[int, Optional[bytes]]:
        with self._jpeg_lock:
            return self.frame_seq, self._latest_jpeg

    def get_latest_detections(self) -> List[Dict[str, Any]]:
        with self._jpeg_lock:
            return list(self._latest_detections)

    def get_latest_raw_frame(self) -> Optional[np.ndarray]:
        with self._jpeg_lock:
            return self._latest_raw_frame.copy() if self._latest_raw_frame is not None else None

    def _enqueue_frame(self, frame: np.ndarray, frame_num: int) -> None:
        if self._frame_queue.full():
            try:
                self._frame_queue.get_nowait()
            except queue.Empty:
                pass
        try:
            self._frame_queue.put_nowait((frame_num, frame))
        except queue.Full:
            pass

    def _capture_loop(self) -> None:
        source = _build_video_source(self.source_type, self.uri, fps=self.fps)
        frame_num = 0
        try:
            source.open()
        except Exception as exc:
            self.last_error = f"Open failed: {exc}"
            self.status = "error"
            logger.error(f"[{self.camera_id}] Capture source open failed: {exc}")
            return

        try:
            is_live_device = self.source_type in ("usb", "rtsp", "ip_camera", "drone")
            while not self._stop_event.is_set():
                ok, frame = source.read()
                if not ok or frame is None:
                    if not source._should_continue_after_failure():
                        self.last_error = "Stream ended or consecutive read failures exceeded limit."
                        self.status = "error"
                        break
                    continue
                frame_num += 1
                with self._jpeg_lock:
                    self._latest_raw_frame = frame
                self._enqueue_frame(frame, frame_num)
                if not is_live_device:
                    time.sleep(max(0.01, 1.0 / max(self.fps, 1.0)))
        finally:
            source.release()

    def _process_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                frame_num, frame = self._frame_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if frame_num % self.frame_skip != 0:
                continue

            t0 = time.perf_counter()
            try:
                det_results = self.manager._run_detector(frame, self.confidence_threshold)
                annotated = frame.copy()
                for r in det_results:
                    draw_bounding_box(
                        annotated,
                        (r.x1, r.y1, r.x2, r.y2),
                        label=f"{r.species} {r.confidence:.2f}",
                        color=get_color_for_id(r.class_id),
                    )

                ts_iso = dt.datetime.now(dt.timezone.utc).isoformat()
                detections_raw = [
                    {
                        "detection_id": getattr(r, "detection_id", None),
                        "class_id": r.class_id,
                        "class_name": r.species,
                        "species": r.species,
                        "confidence": round(float(r.confidence), 4),
                        "bbox": self.manager._det_bbox(r),
                        "x1": round(float(r.x1), 2),
                        "y1": round(float(r.y1), 2),
                        "x2": round(float(r.x2), 2),
                        "y2": round(float(r.y2), 2),
                        "timestamp": ts_iso,
                    }
                    for r in det_results
                ]

                # Publish annotated JPEG immediately BEFORE optional DB persistence
                ok_jpg, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
                if ok_jpg:
                    with self._frame_cond:
                        self._latest_jpeg = buf.tobytes()
                        self._latest_detections = detections_raw
                        self.frame_seq += 1
                        self._frame_cond.notify_all()

                elapsed = max(0.001, time.perf_counter() - t0)
                self.measured_fps = round(1.0 / elapsed, 1)
                self.frames_processed += 1
                self.last_frame_ts = time.time()
                self.status = "running"

                tracked_list: List[Dict[str, Any]] = []
                if det_results:
                    tracked_list = self.manager._persist_and_analyze_tracks(
                        camera_id=self.camera_id,
                        frame=frame,
                        det_results=det_results,
                        tracker=self._tracker,
                        speed_estimator=self._speed_estimator,
                        track_stats=self._track_stats,
                        frame_number=frame_num,
                    )

                if detections_raw or (frame_num % 10 == 0):
                    self.manager.broadcast_ws_sync(
                        {
                            "type": "detection",
                            "camera_id": self.camera_id,
                            "frame_number": frame_num,
                            "fps": self.measured_fps,
                            "count": len(detections_raw),
                            "detections": detections_raw,
                            "tracked": tracked_list,
                            "timestamp": ts_iso,
                        }
                    )
            except Exception as exc:
                self.last_error = str(exc)
                logger.error(f"[{self.camera_id}] Pipeline processing error: {exc}")


class CameraPipelineManager:
    """
    Singleton coordinator for YOLO model lifecycle, ByteTrack trackers,
    behavior/anomaly classifiers, and background camera worker threads.
    """

    def __init__(self) -> None:
        self._inference_lock = threading.Lock()
        self._workers_lock = threading.Lock()
        self._workers: Dict[str, CameraWorker] = {}
        self._trackers: Dict[str, ByteTrackTracker] = {}

        self.detector: Optional[BaseDetector] = None
        self.active_model_type: str = "yolo11"
        self.active_model_path: str = "models/yolo11n.pt"
        self.default_confidence: float = 0.40
        self.default_device: str = "auto"

        self.behavior_classifier: Optional[BehaviorClassifier] = None
        self.anomaly_detector: Optional[AnomalyDetector] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def startup_load(self) -> None:
        """Load YOLO detector, behavior classifier, and anomaly detector once at startup."""
        cfg = load_config()
        det_cfg = cfg.get("detection", {})
        beh_cfg = cfg.get("behavior", {})
        anom_cfg = cfg.get("anomaly", {})

        self.active_model_type = str(os.getenv("MODEL_TYPE") or os.getenv("DETECTION__MODEL_TYPE") or det_cfg.get("model_type", "yolo11"))
        explicit_model = os.getenv("MODEL_PATH") or os.getenv("DETECTION__MODEL_PATH")
        raw_model_path = str(explicit_model or det_cfg.get("model_path", "models/yolo11n.pt"))
        self.default_device = str(os.getenv("DEVICE") or os.getenv("DETECTION__DEVICE") or det_cfg.get("device", "auto"))

        # Low-RAM cloud safety: when running on CPU without an explicit model env override,
        # prefer compact yolo11n.pt (5.4 MB) over yolo11m.pt (38.8 MB) to avoid 512 MB OOM crashes.
        if not explicit_model and "yolo11m" in raw_model_path.lower():
            try:
                import torch

                if not torch.cuda.is_available():
                    nano_path = str(resolve_path("models/yolo11n.pt"))
                    if os.path.exists(nano_path):
                        logger.info("CPU-only environment detected without explicit MODEL_PATH; selecting compact yolo11n.pt to save RAM.")
                        raw_model_path = "models/yolo11n.pt"
                        self.default_device = "cpu"
            except Exception:
                pass

        self.active_model_path = str(resolve_path(raw_model_path)) if os.path.exists(str(resolve_path(raw_model_path))) else raw_model_path
        self.default_confidence = float(os.getenv("CONFIDENCE_THRESHOLD") or os.getenv("DETECTION__CONFIDENCE_THRESHOLD") or det_cfg.get("confidence_threshold", 0.35))

        with self._inference_lock:
            self.detector = get_detector(
                model_type=self.active_model_type,
                model_path=self.active_model_path,
                device=self.default_device,
                confidence_threshold=self.default_confidence,
            )

        if self.behavior_classifier is None:
            beh_weights = beh_cfg.get("weights_path")
            self.behavior_classifier = BehaviorClassifier(
                model_type=str(beh_cfg.get("model_type", "lstm")),
                weights_path=str(resolve_path(beh_weights)) if beh_weights else None,
                device=self.default_device,
            )
        if self.anomaly_detector is None:
            self.anomaly_detector = AnomalyDetector(
                method=str(anom_cfg.get("method", "isolation_forest")),
                score_threshold=float(anom_cfg.get("score_threshold", 0.70)),
                iforest_path=str(resolve_path("models/anomaly/isolation_forest.joblib")),
                svm_path=str(resolve_path("models/anomaly/one_class_svm.joblib")),
                autoencoder_path=str(resolve_path("models/anomaly/autoencoder.pt")),
            )

    def ensure_detector(self) -> BaseDetector:
        if self.detector is None:
            self.startup_load()
        assert self.detector is not None
        return self.detector

    def ensure_behavior_classifier(self) -> BehaviorClassifier:
        if self.behavior_classifier is None:
            beh_cfg = load_config().get("behavior", {})
            beh_weights = beh_cfg.get("weights_path")
            self.behavior_classifier = BehaviorClassifier(
                model_type=str(beh_cfg.get("model_type", "lstm")),
                weights_path=str(resolve_path(beh_weights)) if beh_weights else None,
                device=self.default_device,
            )
        return self.behavior_classifier

    def ensure_anomaly_detector(self) -> AnomalyDetector:
        if self.anomaly_detector is None:
            anom_cfg = load_config().get("anomaly", {})
            self.anomaly_detector = AnomalyDetector(
                method=str(anom_cfg.get("method", "isolation_forest")),
                score_threshold=float(anom_cfg.get("score_threshold", 0.70)),
                iforest_path=str(resolve_path("models/anomaly/isolation_forest.joblib")),
                svm_path=str(resolve_path("models/anomaly/one_class_svm.joblib")),
                autoencoder_path=str(resolve_path("models/anomaly/autoencoder.pt")),
            )
        return self.anomaly_detector

    def activate_model(
        self,
        *,
        model_path: str,
        confidence_threshold: Optional[float] = None,
        device: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Thread-safe hot-swap of YOLO model weights."""
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Model weights file not found: '{model_path}'")

        lower = os.path.basename(model_path).lower()
        model_type = "yolov8" if "yolov8" in lower else "yolo11"
        conf = float(confidence_threshold or self.default_confidence)
        dev = device or self.default_device

        new_detector = get_detector(
            model_type=model_type,
            model_path=model_path,
            device=dev,
            confidence_threshold=conf,
        )
        with self._inference_lock:
            self.detector = new_detector
            self.active_model_type = model_type
            self.active_model_path = model_path
            self.default_confidence = conf
            self.default_device = dev

        return {
            "status": "activated",
            "active_model_type": self.active_model_type,
            "active_model_path": self.active_model_path,
            "confidence_threshold": self.default_confidence,
        }

    def get_tracker(self, key: str = "default") -> ByteTrackTracker:
        if key not in self._trackers:
            self._trackers[key] = ByteTrackTracker()
        return self._trackers[key]

    @staticmethod
    def _det_bbox(r: DetectionResult) -> List[float]:
        return [round(float(r.x1), 2), round(float(r.y1), 2), round(float(r.x2), 2), round(float(r.y2), 2)]

    def _run_detector(self, frame: np.ndarray, threshold: float) -> List[DetectionResult]:
        detector = self.ensure_detector()
        with self._inference_lock:
            out = detector.detect(frame, confidence_threshold=threshold)
        if isinstance(out, tuple):
            return out[0]
        return out

    def detect_frame(
        self, frame: np.ndarray, conf: Optional[float] = None, draw: bool = True
    ) -> Tuple[List[Dict[str, Any]], np.ndarray]:
        threshold = float(conf if conf is not None else self.default_confidence)
        results = self._run_detector(frame, threshold)
        annotated = frame.copy() if draw else frame
        dets: List[Dict[str, Any]] = []
        ts_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        for r in results:
            bbox = self._det_bbox(r)
            if draw:
                draw_bounding_box(
                    annotated,
                    tuple(bbox),  # type: ignore[arg-type]
                    label=f"{r.species} {r.confidence:.2f}",
                    color=get_color_for_id(r.class_id),
                )
            dets.append(
                {
                    "detection_id": getattr(r, "detection_id", None),
                    "class_id": r.class_id,
                    "class_name": r.species,
                    "species": r.species,
                    "confidence": round(float(r.confidence), 4),
                    "bbox": bbox,
                    "x1": bbox[0],
                    "y1": bbox[1],
                    "x2": bbox[2],
                    "y2": bbox[3],
                    "timestamp": ts_iso,
                }
            )
        return dets, annotated

    def detect_and_track_frame(
        self,
        *,
        frame: np.ndarray,
        tracker: Optional[ByteTrackTracker] = None,
        frame_number: int = 0,
        conf: Optional[float] = None,
        meters_per_pixel: float = 0.05,
        gps: Optional[Tuple[float, float]] = None,
        camera_id: str = "upload_01",
        analyze_threats: bool = False,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        threshold = float(conf if conf is not None else self.default_confidence)
        raw_results = self._run_detector(frame, threshold)

        active_tracker = tracker or self.get_tracker("api_default")
        active_tracker.speed_estimator.meters_per_pixel = meters_per_pixel
        tracked_objs = active_tracker.update(
            detections=raw_results, frame=frame, frame_number=frame_number
        )
        if analyze_threats:
            try:
                from services.threat_service import threat_service

                threat_service.analyze_frame(
                    camera_id=camera_id,
                    frame=frame,
                    tracked_objects=tracked_objs,
                    raw_detections=raw_results,
                    frame_number=frame_number,
                    gps_coords=gps,
                )
            except Exception as exc:
                logger.debug(f"Upload threat evaluation warning: {exc}")

        dets = [
            {
                "species": r.species,
                "confidence": round(float(r.confidence), 4),
                "bbox": self._det_bbox(r),
                "class_id": r.class_id,
            }
            for r in raw_results
        ]
        tracked = [
            {
                "tracking_id": t.tracking_id,
                "species": t.species,
                "bbox": list(t.bbox),
                "position": list(t.current_position),
                "speed_mps": round(float(t.speed), 3),
                "distance_travelled_m": round(float(t.distance_travelled), 3),
                "trail": [list(pt) for pt in t.trajectory],
                "confidence": round(float(t.confidence), 4),
            }
            for t in tracked_objs
        ]
        return dets, tracked

    def _persist_and_analyze_tracks(
        self,
        *,
        camera_id: str,
        frame: np.ndarray,
        det_results: List[DetectionResult],
        tracker: ByteTrackTracker,
        speed_estimator: SpeedEstimator,
        track_stats: Dict[int, Dict[str, Any]],
        frame_number: int,
    ) -> List[Dict[str, Any]]:
        """Persist ByteTrack trails, behavior classifications, and anomaly alerts."""
        tracker.speed_estimator.meters_per_pixel = speed_estimator.meters_per_pixel
        tracked_objs = tracker.update(det_results, frame=frame, frame_number=frame_number)
        beh_clf = self.ensure_behavior_classifier()
        anom_det = self.ensure_anomaly_detector()
        tracked_out: List[Dict[str, Any]] = []
        neighbor_positions = [t.current_position for t in tracked_objs]

        with session_scope() as db:
            active_fences = db.query(Geofence).filter(Geofence.is_active == True).all()

            for t in tracked_objs:
                animal = crud.get_or_create_animal(
                    db, track_uid=f"trk_{t.tracking_id}", species=t.species
                )
                crud.log_tracking_event(
                    db,
                    animal_id=animal.id,
                    tracking_id=t.tracking_id,
                    pos=t.current_position,
                    speed_mps=t.speed,
                    distance_travelled_m=t.distance_travelled,
                    camera_id=camera_id,
                )

                stats = track_stats.setdefault(
                    t.tracking_id,
                    {"speeds": [], "ars": [], "inactive_s": 0.0, "running_s": 0.0, "last_ts": time.time()},
                )
                now = time.time()
                dt_sec = max(0.05, now - stats["last_ts"])
                stats["last_ts"] = now

                x1, y1, x2, y2 = t.bbox
                ar = (y2 - y1) / max(x2 - x1, 1.0)
                stats["speeds"] = (stats["speeds"] + [t.speed])[-30:]
                stats["ars"] = (stats["ars"] + [ar])[-30:]
                stats["inactive_s"] = stats["inactive_s"] + dt_sec if t.speed < 0.15 else 0.0
                stats["running_s"] = stats["running_s"] + dt_sec if t.speed > 4.0 else 0.0

                prev_pos = t.trajectory[-2] if len(t.trajectory) >= 2 else None
                prev_prev_pos = t.trajectory[-3] if len(t.trajectory) >= 3 else None

                beh = beh_clf.update_and_classify(
                    tracking_id=t.tracking_id,
                    curr_pos=t.current_position,
                    prev_pos=prev_pos,
                    prev_prev_pos=prev_prev_pos,
                    bbox=t.bbox,
                    speed_mps=t.speed,
                    neighbor_positions=neighbor_positions,
                )
                beh_method = "model" if beh.get("is_ai_model") else "rule_based"
                crud.log_behavior(
                    db,
                    animal_id=animal.id,
                    behavior=beh["behavior"],
                    confidence=beh["confidence"],
                    duration_seconds=dt_sec,
                    camera_id=camera_id,
                )

                distance_to_fence = 100.0
                for gf in active_fences:
                    try:
                        poly = json.loads(gf.polygon_json or "[]")
                        if gf.zone_type == "perimeter" and len(poly) >= 3:
                            if not _point_in_polygon(t.current_position[0], t.current_position[1], poly):
                                distance_to_fence = -1.0
                    except Exception:
                        pass

                anom = anom_det.evaluate(
                    tracking_id=t.tracking_id,
                    speed_history=stats["speeds"],
                    aspect_ratios=stats["ars"],
                    distance_to_fence_m=distance_to_fence,
                    inactivity_seconds=stats["inactive_s"],
                    running_seconds=stats["running_s"],
                    behavior_type=beh["behavior"],
                )
                if anom is not None:
                    anom_sev = (
                        anom["severity"].value
                        if hasattr(anom["severity"], "value")
                        else str(anom["severity"])
                    ).lower()
                    crud.log_anomaly(
                        db,
                        animal_id=animal.id,
                        anomaly_type=anom["anomaly_type"],
                        anomaly_score=anom["anomaly_score"],
                        severity=anom_sev,
                        confidence=anom["confidence"],
                        camera_id=camera_id,
                        details=anom["details"],
                    )
                    rule_map = {
                        "FENCE_ESCAPE": "geofence_escape",
                        "PROLONGED_INACTIVITY": "no_movement",
                        "CONTINUOUS_RUNNING": "continuous_running",
                        "MEDICAL_EMERGENCY": "injury_suspicion",
                        "ANIMAL_FALL": "injury_suspicion",
                    }
                    atype = rule_map.get(anom["anomaly_type"], anom["anomaly_type"].lower())
                    alert_service.raise_alert(
                        alert_type=atype,
                        severity=anom_sev,
                        message=f"[{camera_id}] Track #{t.tracking_id} ({t.species}): {anom['details']}",
                        entity_key=f"{camera_id}:{t.tracking_id}:{atype}",
                        animal_id=animal.id,
                        camera_id=camera_id,
                    )

                if beh["behavior"] in ("limping", "injury"):
                    alert_service.raise_alert(
                        alert_type="injury_suspicion",
                        severity="high",
                        message=f"[{camera_id}] Suspected injury/limping for Track #{t.tracking_id} ({t.species}).",
                        entity_key=f"{camera_id}:{t.tracking_id}:injury_suspicion",
                        animal_id=animal.id,
                        camera_id=camera_id,
                    )

                tracked_out.append(
                    {
                        "tracking_id": t.tracking_id,
                        "species": t.species,
                        "speed_mps": round(float(t.speed), 3),
                        "behavior": beh["behavior"],
                        "behavior_method": beh_method,
                        "anomaly": anom["anomaly_type"] if anom else None,
                    }
                )
        try:
            from services.threat_service import threat_service

            threat_res = threat_service.analyze_frame(
                camera_id=camera_id,
                frame=frame,
                tracked_objects=tracked_objs,
                raw_detections=det_results,
                frame_number=frame_number,
            )
            if threat_res.get("primary") is not None and tracked_out:
                tracked_out[0]["threat_level"] = threat_res["alert_level"]
                tracked_out[0]["threat_type"] = threat_res["primary"].threat_type
        except Exception as exc:
            logger.debug(f"[{camera_id}] Threat evaluation skipped: {exc}")
        return tracked_out

    def process_pipeline_frame(
        self,
        *,
        camera_id: str,
        frame: np.ndarray,
        tracker: ByteTrackTracker,
        speed_estimator: SpeedEstimator,
        track_stats: Dict[int, Dict[str, Any]],
        frame_number: int,
        conf: float,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], np.ndarray]:
        det_results = self._run_detector(frame, conf)
        annotated = frame.copy()
        for r in det_results:
            draw_bounding_box(
                annotated,
                (r.x1, r.y1, r.x2, r.y2),
                label=f"{r.species} {r.confidence:.2f}",
                color=get_color_for_id(r.class_id),
            )
        dets_out = [
            {
                "species": r.species,
                "confidence": round(float(r.confidence), 4),
                "bbox": self._det_bbox(r),
            }
            for r in det_results
        ]
        tracked_out = self._persist_and_analyze_tracks(
            camera_id=camera_id,
            frame=frame,
            det_results=det_results,
            tracker=tracker,
            speed_estimator=speed_estimator,
            track_stats=track_stats,
            frame_number=frame_number,
        )
        return dets_out, tracked_out, annotated

    def start_camera(self, camera_id: str) -> Dict[str, Any]:
        with self._workers_lock:
            existing = self._workers.get(camera_id)
            if existing and existing.status == "running":
                return {"camera_id": camera_id, "status": "already_running"}

            with session_scope() as db:
                cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
                if cam is None:
                    raise KeyError(f"Camera '{camera_id}' not found")
                cam.status = "running"
                cam.is_active = True
                cam.last_ping = dt.datetime.now(dt.timezone.utc)
                src_type = cam.camera_type.value if hasattr(cam.camera_type, "value") else str(cam.camera_type)
                uri = cam.url
                fps = cam.fps or 30.0
                mpp = cam.meters_per_pixel or 0.05

            frame_skip = int(os.getenv("CAMERA_FRAME_SKIP", "1"))
            worker = CameraWorker(
                camera_id=camera_id,
                source_type=src_type,
                uri=uri,
                fps=fps,
                frame_skip=frame_skip,
                meters_per_pixel=mpp,
                confidence_threshold=self.default_confidence,
                manager=self,
            )
            self._workers[camera_id] = worker
            worker.start()
            return {"camera_id": camera_id, "status": worker.status}

    def stop_camera(self, camera_id: str) -> Dict[str, Any]:
        with self._workers_lock:
            worker = self._workers.pop(camera_id, None)
            if worker is not None:
                worker.stop()
            with session_scope() as db:
                cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
                if cam is not None:
                    cam.status = "stopped"
            return {"camera_id": camera_id, "status": "stopped"}

    def stop_all(self) -> None:
        with self._workers_lock:
            for cam_id, worker in list(self._workers.items()):
                try:
                    worker.stop()
                except Exception as exc:
                    logger.warning(f"Error stopping camera {cam_id}: {exc}")
            self._workers.clear()

    def get_worker_jpeg(self, camera_id: Optional[str] = None) -> Optional[bytes]:
        with self._workers_lock:
            if camera_id and camera_id in self._workers:
                return self._workers[camera_id].get_latest_jpeg()
            for worker in self._workers.values():
                jpg = worker.get_latest_jpeg()
                if jpg is not None:
                    return jpg
        return None

    def get_worker_frame_packet(self, camera_id: str) -> Tuple[int, Optional[bytes]]:
        with self._workers_lock:
            w = self._workers.get(camera_id)
            if w is not None:
                return w.get_latest_frame_packet()
        return 0, None

    def get_worker_detections(self, camera_id: str) -> Tuple[List[Dict[str, Any]], float]:
        with self._workers_lock:
            w = self._workers.get(camera_id)
            if w is not None:
                return w.get_latest_detections(), w.measured_fps
        return [], 0.0

    def get_worker_raw_frame(self, camera_id: Optional[str] = None) -> Optional[np.ndarray]:
        with self._workers_lock:
            if camera_id and camera_id in self._workers:
                return self._workers[camera_id].get_latest_raw_frame()
            for worker in self._workers.values():
                frm = worker.get_latest_raw_frame()
                if frm is not None:
                    return frm
        return None

    def get_workers_status(self) -> List[Dict[str, Any]]:
        with self._workers_lock:
            return [
                {
                    "camera_id": w.camera_id,
                    "status": w.status,
                    "frames_processed": w.frames_processed,
                    "last_frame_ts": w.last_frame_ts,
                    "last_error": w.last_error,
                }
                for w in self._workers.values()
            ]

    def broadcast_ws_sync(self, payload: Dict[str, Any]) -> None:
        if self._loop is None or self._loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(detection_ws_manager.broadcast(payload), self._loop)
        except Exception:
            pass


pipeline_manager = CameraPipelineManager()
