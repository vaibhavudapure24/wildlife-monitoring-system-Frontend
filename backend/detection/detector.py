"""
Base Animal Detector interface and factory for Wildlife Animal Monitoring.
Supports YOLO11, YOLOv8, and custom fine-tuned weights with CUDA/CPU/ONNX acceleration.
"""

from __future__ import annotations
import os
import time
import abc
from typing import List, Tuple, Optional, Dict, Any

import cv2
import numpy as np

from utils.logger import get_logger
from utils.device import select_device
from utils.config_loader import load_config, load_species_map, resolve_path
from utils.image import draw_bounding_box, get_color_for_id
from detection.postprocessing import DetectionResult

logger = get_logger(__name__)


class BaseDetector(abc.ABC):
    """
    Abstract interface for all wildlife detection models.
    """
    def __init__(
        self,
        model_path: Optional[str] = None,
        confidence_threshold: float = 0.35,
        iou_threshold: float = 0.45,
        device: str = "auto",
        species_map_path: Optional[str] = None,
        half_precision: bool = False,
    ):
        self.model_path = model_path or "models/yolo11n.pt"
        self.confidence_threshold = confidence_threshold
        self.iou_threshold = iou_threshold
        self.device_str = device
        self.half_precision = bool(half_precision)
        self.torch_device = select_device(device)
        self.species_map_path = species_map_path or "configs/species_map.yaml"
        self.species_map = self._load_species_map()
        self.model = None
        self.model_names: Dict[int, str] = {}
        self.is_coco_model: bool = True
        self._load_model()

    @abc.abstractmethod
    def _load_model(self) -> None:
        """Loads model weights to the target device."""
        pass

    @abc.abstractmethod
    def detect(
        self,
        frame: np.ndarray,
        confidence_threshold: Optional[float] = None,
        frame_number: int = 0,
        timestamp: Optional[float] = None,
    ) -> List[DetectionResult]:
        """
        Executes inference on an input frame and returns standardized DetectionResults.
        """
        pass

    def _sync_model_metadata(self) -> None:
        """Inspect actual class names from the loaded Ultralytics model."""
        raw_names = getattr(self.model, "names", None) or {}
        if isinstance(raw_names, (list, tuple)):
            self.model_names = {i: str(v) for i, v in enumerate(raw_names)}
        elif isinstance(raw_names, dict):
            self.model_names = {int(k): str(v) for k, v in raw_names.items()}
        else:
            self.model_names = {}

        # Standard 80-class COCO weights are general object/common-animal detectors,
        # NOT a custom wild-species model.
        self.is_coco_model = (
            len(self.model_names) == 80
            and self.model_names.get(0) == "person"
            and self.model_names.get(20) == "elephant"
        )

    def _load_species_map(self) -> Dict[int, str]:
        """Loads custom_wildlife class ID mappings from species_map.yaml (used only for custom wildlife checkpoints)."""
        resolved = resolve_path(self.species_map_path)
        if not os.path.exists(resolved):
            logger.warning(f"Species map not found at {resolved}, using model class names.")
            return {}
        try:
            cfg = load_species_map(resolved)
            mapping: Dict[int, str] = {}
            entries = cfg.get("custom_wildlife") or {}
            for k, v in entries.items():
                mapping[int(k)] = str(v)
            return mapping
        except Exception as e:
            logger.warning(f"Failed to parse species map: {e}")
            return {}

    def get_species_name(self, class_id: int, fallback_name: str = "") -> str:
        """
        Resolves detected class label from the actual loaded model weights.
        Applies custom_wildlife mapping only when running a non-COCO custom model.
        """
        if not self.is_coco_model and class_id in self.species_map:
            return self.species_map[class_id]
        if class_id in self.model_names:
            return self.model_names[class_id]
        return fallback_name or f"class_{class_id}"

    def draw(
        self,
        frame: np.ndarray,
        detections: List[DetectionResult],
        show_tracking_id: bool = True,
    ) -> np.ndarray:
        """
        Renders bounding boxes, species name, confidence, and tracking ID on the frame.
        """
        annotated = frame.copy()
        for det in detections:
            color = get_color_for_id(det.tracking_id if det.tracking_id is not None else det.class_id)
            track_label = f" #{det.tracking_id}" if (show_tracking_id and det.tracking_id is not None) else ""
            label = f"{det.species}{track_label} {det.confidence * 100:.1f}%"
            annotated = draw_bounding_box(
                annotated,
                (det.x1, det.y1, det.x2, det.y2),
                label=label,
                color=color,
                thickness=2,
            )
        return annotated


def get_detector(
    cfg=None,
    model_type: Optional[str] = None,
    model_path: Optional[str] = None,
    confidence_threshold: Optional[float] = None,
    device: Optional[str] = None,
) -> BaseDetector:
    """
    Factory method to instantiate the appropriate detector based on configuration.
    """
    config = cfg or load_config()
    det_cfg = config.detection

    m_type = (model_type or os.getenv("MODEL_TYPE") or det_cfg.model_type).lower()
    m_path = model_path or os.getenv("MODEL_PATH") or det_cfg.model_path
    conf = confidence_threshold or float(os.getenv("CONFIDENCE_THRESHOLD", det_cfg.confidence_threshold))
    iou = float(os.getenv("IOU_THRESHOLD", det_cfg.iou_threshold))
    dev = device or os.getenv("DEVICE", det_cfg.device)
    half_prec = bool(det_cfg.get("half_precision", False))

    # Import specialized detectors
    if "v8" in m_type:
        from detection.yolov8_detector import YOLOv8Detector
        return YOLOv8Detector(
            model_path=m_path,
            confidence_threshold=conf,
            iou_threshold=iou,
            device=dev,
            species_map_path=det_cfg.species_map_path,
            half_precision=half_prec,
        )
    else:
        # Default to YOLO11
        from detection.yolo11_detector import YOLO11Detector
        return YOLO11Detector(
            model_path=m_path,
            confidence_threshold=conf,
            iou_threshold=iou,
            device=dev,
            species_map_path=det_cfg.species_map_path,
            half_precision=half_prec,
        )


# Compatibility alias
AnimalDetector = BaseDetector
