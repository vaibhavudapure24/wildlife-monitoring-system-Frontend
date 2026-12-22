"""
Async Upload Job Service (image & video detection/tracking jobs backed by `jobs` table).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

import cv2

from database import crud
from database.database import session_scope
from database.models import Job
from services.camera_pipeline import pipeline_manager
from tracking.bytetrack_tracker import ByteTrackTracker
from utils.image import encode_image_to_base64
from utils.logger import get_logger
from utils.security import ALLOWED_VIDEO_EXTENSIONS

logger = get_logger(__name__)


class JobService:
    """Manages async image and video upload inference jobs."""

    def __init__(self, max_workers: int = 2) -> None:
        self._max_workers = max_workers
        self._executor: Optional[ThreadPoolExecutor] = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="upload-job"
        )

    def _ensure_executor(self) -> ThreadPoolExecutor:
        if self._executor is None or getattr(self._executor, "_shutdown", False):
            self._executor = ThreadPoolExecutor(
                max_workers=self._max_workers, thread_name_prefix="upload-job"
            )
        return self._executor

    def create_upload_job(
        self,
        *,
        file_path: str,
        filename: str,
        camera_id: str = "upload_01",
        conf: float = 0.40,
        frame_skip: int = 3,
    ) -> Dict[str, Any]:
        ext = os.path.splitext(filename)[1].lower()
        is_video = ext in ALLOWED_VIDEO_EXTENSIONS
        job_id = uuid.uuid4().hex
        job_type = "video_process" if is_video else "image_detect"

        now = dt.datetime.now(dt.timezone.utc)
        with session_scope() as db:
            job = Job(
                id=job_id,
                job_type=job_type,
                status="pending",
                filename=filename,
                file_path=file_path,
                progress_pct=0.0,
                created_at=now,
                updated_at=now,
            )
            db.add(job)

        self._ensure_executor().submit(
            self._run_job,
            job_id=job_id,
            file_path=file_path,
            is_video=is_video,
            camera_id=camera_id,
            conf=conf,
            frame_skip=max(1, frame_skip),
        )
        return {
            "job_id": job_id,
            "job_type": job_type,
            "status": "pending",
            "filename": filename,
        }

    def _update_job(self, job_id: str, **fields: Any) -> None:
        with session_scope() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if job is None:
                return
            for k, v in fields.items():
                setattr(job, k, v)
            job.updated_at = dt.datetime.now(dt.timezone.utc)

    def _run_job(
        self,
        *,
        job_id: str,
        file_path: str,
        is_video: bool,
        camera_id: str,
        conf: float,
        frame_skip: int,
    ) -> None:
        self._update_job(job_id, status="running", progress_pct=5.0)
        try:
            if is_video:
                result = self._process_video(job_id, file_path, camera_id, conf, frame_skip)
            else:
                result = self._process_image(file_path, camera_id, conf)
            self._update_job(
                job_id,
                status="completed",
                progress_pct=100.0,
                result_json=json.dumps(result),
            )
        except Exception as exc:
            logger.error(f"Job {job_id} failed: {exc}")
            self._update_job(job_id, status="failed", error_message=str(exc))

    def _process_image(self, file_path: str, camera_id: str, conf: float) -> Dict[str, Any]:
        frame = cv2.imread(file_path)
        if frame is None:
            raise ValueError("Uploaded file could not be decoded as an image.")

        detections, annotated = pipeline_manager.detect_frame(frame, conf=conf, draw=True)
        out_dir = "outputs/annotated"
        os.makedirs(out_dir, exist_ok=True)
        annotated_path = os.path.join(out_dir, f"ann_{os.path.basename(file_path)}")
        cv2.imwrite(annotated_path, annotated)

        with session_scope() as db:
            for d in detections:
                crud.log_detection(
                    db=db,
                    species=d["species"],
                    confidence=d["confidence"],
                    bbox=tuple(d["bbox"]),
                    camera_id=camera_id,
                    image_path=annotated_path,
                )

        return {
            "count": len(detections),
            "detections": detections,
            "annotated_path": annotated_path,
            "annotated_image_b64": encode_image_to_base64(annotated),
        }

    def _process_video(
        self, job_id: str, file_path: str, camera_id: str, conf: float, frame_skip: int
    ) -> Dict[str, Any]:
        cap = cv2.VideoCapture(file_path)
        if not cap.isOpened():
            raise ValueError("Uploaded video could not be opened by OpenCV.")

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        tracker = ByteTrackTracker()
        frame_idx = 0
        processed_frames = 0
        species_totals: Dict[str, int] = {}
        unique_track_ids = set()

        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                frame_idx += 1
                if frame_idx % frame_skip != 0:
                    continue

                detections_raw, tracked = pipeline_manager.detect_and_track_frame(
                    frame=frame,
                    tracker=tracker,
                    frame_number=frame_idx,
                    conf=conf,
                    camera_id=camera_id,
                    analyze_threats=True,
                )
                processed_frames += 1

                for d in detections_raw:
                    sp = d["species"]
                    species_totals[sp] = species_totals.get(sp, 0) + 1
                for t in tracked:
                    unique_track_ids.add(t["tracking_id"])

                if total_frames > 0 and processed_frames % 10 == 0:
                    pct = min(95.0, round((frame_idx / total_frames) * 90.0 + 5.0, 1))
                    self._update_job(job_id, progress_pct=pct)
        finally:
            cap.release()

        return {
            "total_frames": total_frames,
            "processed_frames": processed_frames,
            "unique_tracks": len(unique_track_ids),
            "track_ids": sorted(unique_track_ids),
            "species_counts": species_totals,
        }

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with session_scope() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if job is None:
                return None
            return {
                "id": job.id,
                "job_type": job.job_type,
                "status": job.status,
                "filename": job.filename,
                "progress_pct": job.progress_pct,
                "result": json.loads(job.result_json) if job.result_json else None,
                "error_message": job.error_message,
                "created_at": job.created_at.isoformat(),
                "updated_at": job.updated_at.isoformat(),
            }

    def shutdown(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=False)
            self._executor = None


job_service = JobService()
