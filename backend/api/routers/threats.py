"""
Wildlife Protection, Attack & Hunting Threat Monitoring Router.

Endpoints:
- GET  /threats/status
- GET  /threats/incidents
- GET  /threats/incidents/{incident_id}
- POST /threats/incidents/{incident_id}/review
- GET  /threats/incidents/{incident_id}/screenshot
- GET  /threats/export
- POST /threats/test-email
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import os
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.dependencies import Principal, require_admin, require_viewer
from database.database import get_db
from database.models import WildlifeIncident
from services.threat_service import threat_service

router = APIRouter(prefix="/threats", tags=["Wildlife Threat Protection"])


class IncidentReviewRequest(BaseModel):
    incident_status: Literal["OPEN", "REVIEWED", "FALSE_ALARM", "ESCALATED"] = Field("REVIEWED")


class SmtpConfigRequest(BaseModel):
    smtp_user: str = Field(..., min_length=3, max_length=200)
    smtp_password: str = Field(..., min_length=4, max_length=200)
    smtp_host: str = Field("smtp.gmail.com", min_length=3, max_length=120)
    smtp_port: int = Field(587, ge=1, le=65535)
    recipient_email: str = Field("vaibhavudapure16@gmail.com", min_length=3, max_length=200)
    persist_to_env: bool = True
    send_test: bool = True


@router.get("/status", summary="Live wildlife threat status (GREEN/YELLOW/RED), counts, and recent incidents")
def get_threat_status(_principal: Principal = Depends(require_viewer)):
    return threat_service.get_live_summary()


@router.get("/incidents", summary="List and filter wildlife_incidents records")
def list_threat_incidents(
    alert_level: Optional[str] = Query(None, description="GREEN | YELLOW | RED"),
    incident_status: Optional[str] = Query(None, description="OPEN | REVIEWED | FALSE_ALARM | ESCALATED"),
    threat_type: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    q = db.query(WildlifeIncident)
    if alert_level:
        q = q.filter(WildlifeIncident.alert_level == alert_level.upper())
    if incident_status:
        q = q.filter(WildlifeIncident.incident_status == incident_status.upper())
    if threat_type:
        q = q.filter(WildlifeIncident.threat_type == threat_type)
    total = q.count()
    rows = q.order_by(WildlifeIncident.timestamp.desc()).offset(offset).limit(limit).all()
    return {
        "total": total,
        "count": len(rows),
        "incidents": [threat_service.serialize_incident(r) for r in rows],
    }


@router.get("/incidents/{incident_id}", summary="Get a single wildlife threat incident record")
def get_threat_incident(
    incident_id: str,
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    row = db.query(WildlifeIncident).filter(WildlifeIncident.incident_id == incident_id).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Incident '{incident_id}' not found.")
    return threat_service.serialize_incident(row)


@router.post("/incidents/{incident_id}/review", summary="Mark incident as reviewed, false alarm, or escalated")
def review_threat_incident(
    incident_id: str,
    body: IncidentReviewRequest,
    principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    row = db.query(WildlifeIncident).filter(WildlifeIncident.incident_id == incident_id).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Incident '{incident_id}' not found.")
    row.incident_status = body.incident_status
    row.reviewed_by = principal.username
    row.reviewed_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    db.refresh(row)
    return threat_service.serialize_incident(row)


@router.get("/incidents/{incident_id}/screenshot", summary="View or download incident screenshot/video evidence")
def get_incident_evidence_media(
    incident_id: str,
    kind: Literal["incident", "pre", "post", "clip"] = Query("incident"),
    download: bool = Query(False),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    row = db.query(WildlifeIncident).filter(WildlifeIncident.incident_id == incident_id).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Incident '{incident_id}' not found.")

    path_map = {
        "incident": row.screenshot_path,
        "pre": row.pre_incident_path,
        "post": row.post_incident_path,
        "clip": row.video_clip_path,
    }
    target = path_map.get(kind) or row.screenshot_path
    if not target or not os.path.exists(target):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Captured evidence file not found on disk.")

    ext = os.path.splitext(target)[1].lower()
    media_type = "video/mp4" if ext == ".mp4" else "image/jpeg"
    fname = f"{incident_id}_{kind}{ext or '.jpg'}"
    if download:
        return FileResponse(path=target, media_type=media_type, filename=fname)
    return FileResponse(path=target, media_type=media_type)


@router.get("/export", summary="Export wildlife_incidents report as CSV or PDF")
def export_threat_incidents(
    format: Literal["csv", "pdf"] = Query("csv"),
    limit: int = Query(500, ge=1, le=2000),
    _principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    rows = db.query(WildlifeIncident).order_by(WildlifeIncident.timestamp.desc()).limit(limit).all()

    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "incident_id", "timestamp", "alert_level", "threat_type", "animal_species",
            "confidence_score", "latitude", "longitude", "camera_id",
            "email_status", "incident_status", "screenshot_path", "description",
        ])
        for r in rows:
            writer.writerow([
                r.incident_id,
                r.timestamp.isoformat() if r.timestamp else "",
                r.alert_level,
                r.threat_type,
                r.animal_species,
                round(float(r.confidence_score or 0.0), 4),
                r.latitude if r.latitude is not None else "",
                r.longitude if r.longitude is not None else "",
                r.camera_id or "",
                r.email_status,
                r.incident_status,
                r.screenshot_path or "",
                r.description or "",
            ])
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="wildlife_incidents_report.csv"'},
        )

    # PDF via reportlab
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=letter)
    w, h = letter
    y = h - 48
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, "Wildlife Protection & Threat Incident Report")
    y -= 18
    c.setFont("Helvetica", 9)
    c.drawString(40, y, f"Generated UTC: {dt.datetime.now(dt.timezone.utc).isoformat()} | Total Incidents: {len(rows)}")
    y -= 24

    for r in rows[:40]:
        if y < 65:
            c.showPage()
            y = h - 48
            c.setFont("Helvetica", 9)
        ts_str = r.timestamp.strftime("%Y-%m-%d %H:%M:%S") if r.timestamp else ""
        c.setFont("Helvetica-Bold", 9)
        c.drawString(40, y, f"[{r.alert_level}] {r.incident_id} | {r.threat_type} | {r.animal_species} ({r.confidence_score*100:.0f}%)")
        y -= 12
        c.setFont("Helvetica", 8)
        gps_str = f"{r.latitude:.5f}, {r.longitude:.5f}" if r.latitude is not None and r.longitude is not None else "No GPS"
        c.drawString(50, y, f"Time: {ts_str} | Cam: {r.camera_id} | GPS: {gps_str} | Email: {r.email_status} | Status: {r.incident_status}")
        y -= 16

    c.save()
    pdf_buf.seek(0)
    return StreamingResponse(
        pdf_buf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="wildlife_incidents_report.pdf"'},
    )


@router.post("/test-email", summary="Send a test threat alert email to configured recipient (admin)")
def send_test_threat_email(_admin: Principal = Depends(require_admin)):
    return threat_service.send_test_threat_email()


@router.post("/config-smtp", summary="Configure Gmail SMTP credentials in backend .env and verify delivery (admin)")
def configure_threat_smtp(
    body: SmtpConfigRequest,
    _admin: Principal = Depends(require_admin),
):
    try:
        return threat_service.configure_smtp(
            smtp_user=body.smtp_user,
            smtp_password=body.smtp_password,
            smtp_host=body.smtp_host,
            smtp_port=body.smtp_port,
            recipient_email=body.recipient_email,
            persist_to_env=body.persist_to_env,
            send_test=body.send_test,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
