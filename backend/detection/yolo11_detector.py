"""
YOLO11 Detector implementation for Wildlife Monitoring System.
"""

import os
from typing import List, Optional
import numpy as np

from utils.logger import get_logger
from utils.config_loader import resolve_path
from detection.detector import BaseDetector
from detection.postprocessing import DetectionResult

logger = get_logger(__name__)


class YOLO11Detector(BaseDetector):
    """
    Detector implementation using Ultralytics YOLO11.
    """
    def _load_model(self) -> None:
        from ultralytics import YOLO

        resolved = str(resolve_path(self.model_path))
        if not os.path.exists(resolved) and not resolved.endswith(".pt"):
            resolved = "yolo11n.pt"
            logger.info(f"Custom model '{self.model_path}' not found locally; auto-loading base YOLO11 weights: yolo11n.pt")
        elif not os.path.exists(resolved) and resolved.endswith(".pt") and not os.path.isabs(resolved):
            # Ultralytics can auto-download standard weights like yolo11n.pt
            resolved = os.path.basename(resolved) if "yolo11" in resolved else "yolo11n.pt"

        logger.info(f"Initializing YOLO11 detector from '{resolved}' on {self.torch_device}")
        try:
            self.model = YOLO(resolved)
            self.model.to(str(self.torch_device))
        except Exception as e:
            logger.warning(f"Error loading YOLO11 model on {self.torch_device}: {e}. Retrying on CPU.")
            self.model = YOLO("yolo11n.pt")
            self.model.to("cpu")
            self.torch_device = "cpu"
        self._sync_model_metadata()

    def detect(
        self,
        frame: np.ndarray,
        confidence_threshold: Optional[float] = None,
        frame_number: int = 0,
        timestamp: Optional[float] = None,
    ) -> List[DetectionResult]:
        if frame is None or frame.size == 0:
            raise ValueError("Input frame for detection is empty or None.")
        if self.model is None:
            raise RuntimeError("YOLO11 model is not loaded.")

        conf = confidence_threshold if confidence_threshold is not None else self.confidence_threshold
        is_cuda = str(self.torch_device).startswith("cuda")
        cpu_imgsz = int(os.getenv("DETECTION__IMGSZ", "416"))
        predict_kwargs = {
            "source": frame,
            "conf": conf,
            "iou": self.iou_threshold,
            "device": str(self.torch_device),
            "imgsz": 640 if is_cuda else cpu_imgsz,
            "verbose": False,
        }
        if is_cuda and self.half_precision:
            predict_kwargs["half"] = True

        try:
            import torch

            if not is_cuda:
                try:
                    torch.set_num_threads(1)
                except Exception:
                    pass
            with torch.inference_mode():
                results = self.model.predict(**predict_kwargs)
        except Exception as exc:
            logger.error(f"YOLO11 inference error: {exc}")
            raise RuntimeError(f"YOLO11 inference failed: {exc}") from exc

        detections: List[DetectionResult] = []
        if not results:
            return detections

        res = results[0]
        names = res.names or self.model_names or {}

        if res.boxes is not None:
            for box in res.boxes:
                cls_id = int(box.cls.item())
                confidence = float(box.conf.item())
                x1, y1, x2, y2 = [float(v) for v in box.xyxy[0].tolist()]
                fallback_name = names.get(cls_id, f"class_{cls_id}")
                species_name = self.get_species_name(cls_id, fallback_name=fallback_name)

                det = DetectionResult.create(
                    class_id=cls_id,
                    species=species_name,
                    confidence=confidence,
                    bbox=(x1, y1, x2, y2),
                    frame_number=frame_number,
                    timestamp=timestamp,
                )
                detections.append(det)

        return detections
