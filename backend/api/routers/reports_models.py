"""
Reports (PDF/CSV + APScheduler) and Models/Training Management Router.
"""

from __future__ import annotations

import glob
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.dependencies import Principal, require_admin, require_viewer
from database.database import get_db
from database.models import Report
from reports.report_generator import ReportGenerator
from schemas import ModelActivateSchema, ReportCreateSchema, TrainingStartSchema
from services.camera_pipeline import pipeline_manager
from services.scheduler_service import scheduler_service

router = APIRouter(tags=["Reports, Models & Training"])

_training_state: Dict[str, Any] = {
    "process": None,
    "status": "idle",
    "config": None,
    "log_file": "outputs/training.log",
}


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

@router.post("/report", summary="Generate a wildlife monitoring report (PDF/CSV)")
def create_report(
    body: Optional[ReportCreateSchema] = None,
    report_type: Optional[str] = Query(None, pattern="^(daily|weekly|monthly)$"),
    report_format: Optional[str] = Query(None, pattern="^(pdf|csv)$"),
    _principal: Principal = Depends(require_viewer),
):
    rt = report_type or (body.report_type if body else "daily")
    rf = report_format or (body.report_format if body else "pdf")
    gen = ReportGenerator()
    file_path = gen.generate_report(report_type=rt, report_format=rf)
    return {
        "status": "generated",
        "report_type": rt,
        "report_format": rf,
        "file_path": file_path,
        "filename": os.path.basename(file_path),
    }


@router.get("/report", summary="List generated reports")
@router.get("/report/list", include_in_schema=False)
def list_reports(
    limit: int = Query(50, ge=1, le=200),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    rows = db.query(Report).order_by(Report.generated_at.desc()).limit(limit).all()
    items = [
        {
            "id": r.id,
            "report_type": r.report_type,
            "report_format": r.report_format,
            "file_path": r.file_path,
            "filename": os.path.basename(r.file_path),
            "summary": r.summary,
            "generated_at": r.generated_at.isoformat(),
            "download_url": f"/report/{r.id}/download",
        }
        for r in rows
    ]
    return {"reports": items, "count": len(items)}


@router.get("/report/scheduler", summary="Inspect automated APScheduler report status")
def get_report_scheduler_status(_principal: Principal = Depends(require_viewer)):
    return scheduler_service.status()


@router.post("/report/generate", include_in_schema=False)
def generate_report_legacy(
    body: ReportCreateSchema,
    _principal: Principal = Depends(require_viewer),
):
    return create_report(body=body, report_type=body.report_type, report_format=body.report_format, _principal=_principal)


@router.get("/report/{report_id}/download", summary="Download a generated PDF or CSV report")
@router.get("/report/{report_id}/preview", include_in_schema=False)
def download_report(
    report_id: int,
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    rec = db.query(Report).filter(Report.id == report_id).first()
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Report {report_id} not found.")
    if not os.path.exists(rec.file_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report file missing on disk.")
    media = "application/pdf" if rec.report_format == "pdf" else "text/csv"
    return FileResponse(rec.file_path, media_type=media, filename=os.path.basename(rec.file_path))


# ---------------------------------------------------------------------------
# Models & Training
# ---------------------------------------------------------------------------

def _scan_model_weights() -> list[str]:
    models_dir = "models"
    found = []
    if os.path.isdir(models_dir):
        for root, _, files in os.walk(models_dir):
            for fname in files:
                if fname.endswith((".pt", ".onnx", ".joblib")):
                    found.append(os.path.relpath(os.path.join(root, fname), "."))
    return sorted(found)


@router.get("/models", summary="List available model weights and active YOLO detector")
def list_models(_principal: Principal = Depends(require_viewer)):
    det = pipeline_manager.detector
    is_coco = bool(getattr(det, "is_coco_model", True))
    model_names = getattr(det, "model_names", {}) or {}
    return {
        "active_model_type": pipeline_manager.active_model_type,
        "active_model_path": pipeline_manager.active_model_path,
        "confidence_threshold": pipeline_manager.default_confidence,
        "device": pipeline_manager.default_device,
        "detection_mode": "pretrained_coco" if is_coco else "custom_wildlife",
        "is_custom_wildlife_model": not is_coco,
        "supported_classes_count": len(model_names),
        "available_weights": _scan_model_weights(),
    }


@router.post("/models/activate", summary="Hot-swap the active YOLO model weights")
def activate_model(
    body: ModelActivateSchema,
    _admin: Principal = Depends(require_admin),
):
    try:
        return pipeline_manager.activate_model(
            model_path=body.model_path,
            confidence_threshold=body.confidence_threshold,
            device=body.device,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed loading model: {exc}")


@router.post("/training/start", summary="Launch YOLO fine-tuning subprocess (training/train_yolo.py)")
def start_training(
    body: TrainingStartSchema,
    _admin: Principal = Depends(require_admin),
):
    proc = _training_state.get("process")
    if proc is not None and proc.poll() is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Training subprocess already running.")

    if not os.path.exists(body.data_yaml):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Dataset YAML not found at '{body.data_yaml}'.",
        )

    weights = body.base_model or body.model_weights
    batch = body.batch or body.batch_size
    os.makedirs("outputs", exist_ok=True)
    log_fh = open(_training_state["log_file"], "w", encoding="utf-8")
    cmd = [
        sys.executable,
        "training/train_yolo.py",
        "--data", body.data_yaml,
        "--model", weights,
        "--epochs", str(body.epochs),
        "--batch", str(batch),
        "--imgsz", str(body.imgsz),
        "--device", body.device,
    ]
    proc = subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT)
    _training_state["process"] = proc
    _training_state["status"] = "running"
    _training_state["config"] = body.model_dump()
    return {"status": "started", "pid": proc.pid, "command": cmd, "log_file": _training_state["log_file"]}


@router.get("/training/status", summary="Get active/last YOLO training job status")
def get_training_status(_principal: Principal = Depends(require_viewer)):
    proc = _training_state.get("process")
    pid = None
    exit_code = None
    if proc is not None:
        pid = proc.pid
        exit_code = proc.poll()
        if exit_code is None:
            _training_state["status"] = "running"
        elif exit_code == 0:
            _training_state["status"] = "completed"
        else:
            _training_state["status"] = f"failed (exit {exit_code})"

    return {
        "training_status": _training_state["status"],
        "pid": pid,
        "exit_code": exit_code,
        "active_model_type": pipeline_manager.active_model_type,
        "active_model_path": pipeline_manager.active_model_path,
        "available_weights": _scan_model_weights(),
        "behavior_model_trained": bool(getattr(pipeline_manager.behavior_classifier, "is_trained", False)),
        "config": _training_state.get("config"),
    }


class ONNXExportBody(BaseModel):
    model_path: Optional[str] = None
    imgsz: int = Field(640, ge=128, le=1280)
    half: bool = False


@router.post("/models/export-onnx", summary="Export YOLO weights to ONNX for UAV companion edge inference")
def export_model_onnx(
    body: Optional[ONNXExportBody] = None,
    _admin: Principal = Depends(require_admin),
):
    target_path = (body.model_path if body and body.model_path else pipeline_manager.active_model_path) or "models/yolo11n.pt"
    if not os.path.exists(target_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Model weights not found: '{target_path}'")
    try:
        from ultralytics import YOLO

        model = YOLO(target_path)
        exported_path = str(model.export(format="onnx", imgsz=body.imgsz if body else 640, half=bool(body.half if body else False)))
        return {
            "status": "exported",
            "source_model": target_path,
            "onnx_path": exported_path,
            "available_weights": _scan_model_weights(),
        }
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"ONNX export failed: {exc}")


@router.get("/training/datasets", summary="Inspect available YOLO datasets and behavior/anomaly AI weights readiness")
def list_training_datasets(_principal: Principal = Depends(require_viewer)):
    datasets: List[Dict[str, Any]] = []
    if os.path.isdir("datasets"):
        for yaml_file in sorted(glob.glob(os.path.join("datasets", "**", "*.yaml"), recursive=True)):
            try:
                with open(yaml_file, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                base_dir = Path(yaml_file).parent
                splits: Dict[str, int] = {}
                for split in ("train", "val", "test"):
                    sp = data.get(split)
                    if isinstance(sp, str):
                        p = Path(sp) if os.path.isabs(sp) else (base_dir / sp)
                        if p.is_dir():
                            splits[split] = sum(
                                1 for img in p.rglob("*") if img.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
                            )
                datasets.append({
                    "data_yaml": yaml_file,
                    "names": data.get("names", []),
                    "nc": data.get("nc", len(data.get("names", []) or [])),
                    "splits": splits,
                })
            except Exception as exc:
                datasets.append({"data_yaml": yaml_file, "error": str(exc)})

    sample_images = 0
    if os.path.isdir("datasets/sample_images"):
        sample_images = sum(
            1 for f in Path("datasets/sample_images").rglob("*") if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp"}
        )

    beh_clf = pipeline_manager.ensure_behavior_classifier()
    anom_det = pipeline_manager.ensure_anomaly_detector()
    return {
        "datasets": datasets,
        "sample_images_count": sample_images,
        "behavior_model": {
            "type": beh_clf.model_type,
            "is_trained": bool(beh_clf.is_trained),
            "mode": "model" if beh_clf.is_trained else "rule_based",
        },
        "anomaly_models": {
            "method": anom_det.method,
            "isolation_forest_loaded": bool(anom_det.iforest.is_fitted),
            "one_class_svm_loaded": bool(anom_det.svm.is_fitted),
            "autoencoder_loaded": bool(anom_det.autoencoder is not None),
        },
    }
