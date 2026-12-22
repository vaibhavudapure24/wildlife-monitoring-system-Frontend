"""
Wildlife Threat Evidence Capture, Incident Persistence, and Async Email Queue Service.

Integrates:
- Per-camera `ThreatAnalyzer` + rolling pre/post raw frame ring buffer (`outputs/evidence/incidents/<incident_id>/`)
- Persistent `wildlife_incidents` table storage
- Non-blocking background SMTP queue with retry + exponential backoff + duplicate cooldown
- Real-time WebSocket `wildlife_threat` broadcasts and Alert table synchronization
"""

from __future__ import annotations

import datetime as dt
import json
import os
import queue
import threading
import time
import uuid
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np

from api.websocket import detection_ws_manager
from database.database import session_scope
from database.models import WildlifeIncident
from detection.threat_detector import ThreatAnalyzer, ThreatFinding
from notifications.email import EmailNotifier
from services.alert_service import alert_service
from utils.image import draw_bounding_box
from utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_THREAT_RECIPIENT = "vaibhavudapure16@gmail.com"
EVIDENCE_ROOT = os.path.join("outputs", "evidence", "incidents")


class ThreatMonitoringService:
    """Thread-safe coordinator for threat analysis, screenshot/video capture, and queued email alerts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._analyzers: Dict[str, ThreatAnalyzer] = {}
        self._frame_buffers: Dict[str, Deque[np.ndarray]] = {}
        self._pending_post_captures: Dict[str, List[Dict[str, Any]]] = {}
        self._cooldowns: Dict[Tuple[str, str, str, Tuple[int, ...]], float] = {}
        self._live_status: Dict[str, Dict[str, Any]] = {}

        self._email_queue: queue.Queue = queue.Queue(maxsize=256)
        self._email_worker_started = False
        self._stop_event = threading.Event()
        self.email_notifier = EmailNotifier()

    @property
    def cooldown_seconds(self) -> float:
        return max(5.0, float(os.getenv("THREAT_COOLDOWN_SECONDS", "180.0")))

    @property
    def recipient_email(self) -> str:
        raw = os.getenv("THREAT_ALERT_EMAIL") or os.getenv("ALERT_EMAIL_RECIPIENTS") or DEFAULT_THREAT_RECIPIENT
        first = [x.strip() for x in raw.split(",") if x.strip()]
        return first[0] if first else DEFAULT_THREAT_RECIPIENT

    def _ensure_email_worker(self) -> None:
        with self._lock:
            if self._email_worker_started:
                return
            self._email_worker_started = True
            t = threading.Thread(target=self._email_worker_loop, name="threat-email-worker", daemon=True)
            t.start()

    def _email_worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                task = self._email_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                self._process_email_task(task)
            except Exception as exc:
                logger.error(f"Threat email worker error: {exc}")
            finally:
                self._email_queue.task_done()

    def _process_email_task(self, task: Dict[str, Any]) -> None:
        incident_id = task["incident_id"]
        attempt = int(task.get("attempt", 1))
        max_retries = 3
        ok, err = self.email_notifier.send_html_alert(
            recipients=task["recipients"],
            subject=task["subject"],
            html_body=task["html_body"],
            text_body=task["text_body"],
            snapshot_path=task.get("screenshot_path"),
        )
        if ok:
            self._update_email_status(incident_id, "SENT", None)
            return

        # Configuration missing cannot succeed on retry
        if err and "not configured" in err.lower():
            self._update_email_status(incident_id, "NOT_CONFIGURED", err)
            return

        if attempt < max_retries and not os.getenv("PYTEST_CURRENT_TEST"):
            backoff = 5 * (3 ** (attempt - 1))
            time.sleep(min(backoff, 30))
            task["attempt"] = attempt + 1
            try:
                self._email_queue.put_nowait(task)
                self._update_email_status(incident_id, f"RETRY_{attempt}", err)
                return
            except queue.Full:
                pass

        self._update_email_status(incident_id, "FAILED", err or "Email delivery failed")

    @staticmethod
    def _update_email_status(incident_id: str, email_status: str, error: Optional[str]) -> None:
        try:
            with session_scope() as db:
                row = db.query(WildlifeIncident).filter(WildlifeIncident.incident_id == incident_id).first()
                if row is not None:
                    row.email_status = email_status
                    row.email_error = error
        except Exception as exc:
            logger.warning(f"Could not update email_status for {incident_id}: {exc}")

    def _get_analyzer(self, camera_id: str) -> ThreatAnalyzer:
        with self._lock:
            if camera_id not in self._analyzers:
                self._analyzers[camera_id] = ThreatAnalyzer()
                self._frame_buffers[camera_id] = deque(maxlen=24)
            return self._analyzers[camera_id]

    def _is_in_cooldown(self, camera_id: str, alert_level: str, threat_type: str, animal_ids: List[int]) -> bool:
        key = (camera_id, alert_level, threat_type, tuple(sorted(animal_ids)))
        now = time.monotonic()
        with self._lock:
            last = self._cooldowns.get(key)
            if last is not None and (now - last) < self.cooldown_seconds:
                return True
            self._cooldowns[key] = now
            return False

    def clear_state(self) -> None:
        with self._lock:
            self._analyzers.clear()
            self._frame_buffers.clear()
            self._pending_post_captures.clear()
            self._cooldowns.clear()
            self._live_status.clear()

    @staticmethod
    def _current_drone_gps() -> Tuple[Optional[float], Optional[float]]:
        try:
            from GCS.backend.mavlink_client import mavlink_manager

            telem = mavlink_manager.get_telemetry()
            gps = telem.get("gps") or {}
            lat = gps.get("lat")
            lon = gps.get("lon")
            return (float(lat) if lat is not None else None, float(lon) if lon is not None else None)
        except Exception:
            return None, None

    @staticmethod
    def _render_evidence_frame(
        frame: np.ndarray,
        finding: ThreatFinding,
        tracked_objects: List[Any],
        incident_id: str,
        gps_lat: Optional[float],
        gps_lon: Optional[float],
    ) -> np.ndarray:
        canvas = frame.copy()
        for obj in tracked_objects:
            tid = int(obj.tracking_id)
            sp = str(obj.species).lower()
            is_involved = tid in finding.person_track_ids or tid in finding.animal_track_ids
            color = (0, 0, 255) if (sp == "person" and is_involved) else ((0, 165, 255) if is_involved else (0, 200, 100))
            draw_bounding_box(
                canvas,
                tuple(obj.bbox),
                label=f"{obj.species} #{tid} {float(obj.confidence)*100:.0f}%",
                color=color,
                thickness=3 if is_involved else 2,
            )

        # Header banner
        banner_color = (20, 20, 180) if finding.alert_level == "RED" else (0, 140, 220)
        cv2.rectangle(canvas, (0, 0), (canvas.shape[1], 44), banner_color, -1)
        gps_txt = f" | GPS {gps_lat:.5f}, {gps_lon:.5f}" if gps_lat is not None and gps_lon is not None else ""
        header_txt = f"{finding.alert_level} THREAT: {finding.threat_type} ({finding.confidence_score*100:.0f}%) [{incident_id}]{gps_txt}"
        cv2.putText(canvas, header_txt[:96], (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 2, cv2.LINE_AA)
        return canvas

    def _save_evidence_artifacts(
        self,
        *,
        incident_id: str,
        camera_id: str,
        current_frame: np.ndarray,
        finding: ThreatFinding,
        tracked_objects: List[Any],
        gps_lat: Optional[float],
        gps_lon: Optional[float],
    ) -> Dict[str, Optional[str]]:
        folder = os.path.join(EVIDENCE_ROOT, incident_id)
        os.makedirs(folder, exist_ok=True)

        evidence_frame = self._render_evidence_frame(current_frame, finding, tracked_objects, incident_id, gps_lat, gps_lon)
        screenshot_path = os.path.join(folder, "incident.jpg").replace("\\", "/")
        cv2.imwrite(screenshot_path, evidence_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

        pre_path: Optional[str] = None
        clip_path: Optional[str] = None
        with self._lock:
            buf = list(self._frame_buffers.get(camera_id, []))
        if len(buf) >= 2:
            pre_path = os.path.join(folder, "pre.jpg").replace("\\", "/")
            cv2.imwrite(pre_path, buf[max(0, len(buf) - 4)], [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            try:
                h, w = current_frame.shape[:2]
                clip_candidate = os.path.join(folder, "clip.mp4").replace("\\", "/")
                writer = cv2.VideoWriter(clip_candidate, cv2.VideoWriter_fourcc(*"mp4v"), 8.0, (w, h))
                if writer.isOpened():
                    for fr in buf[-12:]:
                        writer.write(fr)
                    writer.write(evidence_frame)
                    writer.release()
                    clip_path = clip_candidate
            except Exception as exc:
                logger.debug(f"Incident clip write skipped: {exc}")

        with self._lock:
            self._pending_post_captures.setdefault(camera_id, []).append({
                "incident_id": incident_id,
                "folder": folder,
                "countdown": 2,
            })

        return {
            "screenshot_path": screenshot_path,
            "pre_incident_path": pre_path,
            "video_clip_path": clip_path,
        }

    def _handle_post_captures(self, camera_id: str, frame: np.ndarray) -> None:
        completed: List[Tuple[str, str]] = []
        with self._lock:
            items = self._pending_post_captures.get(camera_id, [])
            remaining = []
            for it in items:
                it["countdown"] -= 1
                if it["countdown"] <= 0:
                    completed.append((it["incident_id"], it["folder"]))
                else:
                    remaining.append(it)
            if remaining:
                self._pending_post_captures[camera_id] = remaining
            else:
                self._pending_post_captures.pop(camera_id, None)

        for inc_id, folder in completed:
            post_path = os.path.join(folder, "post.jpg").replace("\\", "/")
            cv2.imwrite(post_path, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            try:
                with session_scope() as db:
                    row = db.query(WildlifeIncident).filter(WildlifeIncident.incident_id == inc_id).first()
                    if row is not None:
                        row.post_incident_path = post_path
            except Exception:
                pass

    def _build_email_bodies(self, incident: WildlifeIncident) -> Tuple[str, str]:
        backend_url = os.getenv("BACKEND_PUBLIC_URL", "http://localhost:8000").rstrip("/")
        dash_url = os.getenv("DASHBOARD_PUBLIC_URL", "http://localhost:5173").rstrip("/")
        screenshot_url = f"{backend_url}/threats/incidents/{incident.incident_id}/screenshot"
        dashboard_link = f"{dash_url}/alerts"
        ts_str = incident.timestamp.isoformat() if incident.timestamp else dt.datetime.now(dt.timezone.utc).isoformat()
        if incident.latitude is not None and incident.longitude is not None:
            gps_line = f"{incident.latitude:.6f}, {incident.longitude:.6f}"
            maps_url = f"https://maps.google.com/?q={incident.latitude:.6f},{incident.longitude:.6f}"
        else:
            gps_line = "Unavailable (no GPS fix)"
            maps_url = ""

        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; color: #1e293b;">
          <h2 style="color: #dc2626;">URGENT: Wildlife Threat Detected – Immediate Attention Required</h2>
          <table cellpadding="6" cellspacing="0" border="1" style="border-collapse: collapse; border-color: #cbd5e1;">
            <tr><td><strong>Incident ID</strong></td><td>{incident.incident_id}</td></tr>
            <tr><td><strong>Date &amp; Time (UTC)</strong></td><td>{ts_str}</td></tr>
            <tr><td><strong>Alert Level</strong></td><td><strong style="color:#dc2626;">{incident.alert_level}</strong></td></tr>
            <tr><td><strong>Threat Category</strong></td><td>{incident.threat_type}</td></tr>
            <tr><td><strong>Animal Species</strong></td><td>{incident.animal_species}</td></tr>
            <tr><td><strong>AI Confidence</strong></td><td>{incident.confidence_score * 100:.1f}%</td></tr>
            <tr><td><strong>Tracking IDs</strong></td><td>{incident.tracking_ids}</td></tr>
            <tr><td><strong>GPS Coordinates</strong></td><td>{gps_line} {f'(<a href="{maps_url}">Open Map</a>)' if maps_url else ''}</td></tr>
            <tr><td><strong>Description</strong></td><td>{incident.description or ''}</td></tr>
            <tr><td><strong>Evidence Screenshot</strong></td><td><a href="{screenshot_url}">{screenshot_url}</a></td></tr>
            <tr><td><strong>Incident Dashboard</strong></td><td><a href="{dashboard_link}">{dashboard_link}</a></td></tr>
          </table>
          <p style="font-size:12px; color:#64748b; margin-top:12px;">
            Automated Wildlife Protection &amp; Threat Monitoring System. Captured screenshot attached when available.
          </p>
        </body>
        </html>
        """
        text_body = (
            f"URGENT: Wildlife Threat Detected - Immediate Attention Required\n"
            f"Incident ID: {incident.incident_id}\n"
            f"Date/Time (UTC): {ts_str}\n"
            f"Alert Level: {incident.alert_level}\n"
            f"Threat Category: {incident.threat_type}\n"
            f"Animal Species: {incident.animal_species}\n"
            f"Confidence: {incident.confidence_score * 100:.1f}%\n"
            f"GPS: {gps_line} {maps_url}\n"
            f"Description: {incident.description}\n"
            f"Screenshot URL: {screenshot_url}\n"
            f"Dashboard: {dashboard_link}\n"
        )
        return html_body, text_body

    def analyze_frame(
        self,
        *,
        camera_id: str,
        frame: np.ndarray,
        tracked_objects: List[Any],
        raw_detections: List[Any],
        frame_number: int = 0,
        gps_coords: Optional[Tuple[Optional[float], Optional[float]]] = None,
        broadcast_ws: bool = True,
        send_email: bool = True,
    ) -> Dict[str, Any]:
        """Evaluate threats on a frame, capture evidence, persist incident, and queue email alerts."""
        analyzer = self._get_analyzer(camera_id)
        self._handle_post_captures(camera_id, frame)

        res = analyzer.evaluate_frame(
            frame=frame,
            tracked_objects=tracked_objects,
            raw_detections=raw_detections,
            frame_number=frame_number,
        )
        with self._lock:
            self._frame_buffers[camera_id].append(frame.copy())

        alert_level: str = res["alert_level"]
        primary: Optional[ThreatFinding] = res["primary"]
        ts_now = dt.datetime.now(dt.timezone.utc)

        with self._lock:
            self._live_status[camera_id] = {
                "camera_id": camera_id,
                "alert_level": alert_level,
                "threat_type": primary.threat_type if primary else None,
                "animal_species": primary.animal_species if primary else None,
                "confidence_score": primary.confidence_score if primary else 0.0,
                "description": primary.description if primary else "No wildlife threat detected.",
                "timestamp": ts_now.isoformat(),
            }

        incident_payload: Optional[Dict[str, Any]] = None
        if primary is not None and (primary.is_critical or primary.alert_level in ("RED", "YELLOW")):
            in_cooldown = self._is_in_cooldown(camera_id, primary.alert_level, primary.threat_type, primary.animal_track_ids)
            if not in_cooldown:
                inc_id = f"INC-{ts_now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
                lat, lon = gps_coords if gps_coords is not None else self._current_drone_gps()
                paths = self._save_evidence_artifacts(
                    incident_id=inc_id,
                    camera_id=camera_id,
                    current_frame=frame,
                    finding=primary,
                    tracked_objects=tracked_objects,
                    gps_lat=lat,
                    gps_lon=lon,
                )

                should_email = send_email and primary.alert_level == "RED"
                email_status = "QUEUED" if should_email else "SKIPPED_NON_CRITICAL"
                trk_json = json.dumps({
                    "person_ids": primary.person_track_ids,
                    "animal_ids": primary.animal_track_ids,
                    "confirmed_frames": primary.confirmed_frames,
                })

                with session_scope() as db:
                    row = WildlifeIncident(
                        incident_id=inc_id,
                        timestamp=ts_now,
                        alert_level=primary.alert_level,
                        threat_type=primary.threat_type,
                        animal_species=primary.animal_species,
                        confidence_score=primary.confidence_score,
                        screenshot_path=paths["screenshot_path"],
                        pre_incident_path=paths["pre_incident_path"],
                        video_clip_path=paths["video_clip_path"],
                        latitude=lat,
                        longitude=lon,
                        tracking_ids=trk_json,
                        description=primary.description,
                        camera_id=camera_id,
                        email_status=email_status,
                        incident_status="OPEN",
                    )
                    db.add(row)
                    db.commit()
                    db.refresh(row)
                    html_body, text_body = self._build_email_bodies(row)
                    incident_payload = self.serialize_incident(row)

                # Mirror into existing Alerts table without triggering duplicate email
                alert_service.raise_alert(
                    alert_type="wildlife_threat",
                    severity="critical" if primary.alert_level == "RED" else "warning",
                    message=f"[{inc_id}] {primary.threat_type} ({primary.animal_species}, {primary.confidence_score*100:.0f}%): {primary.description}",
                    entity_key=f"threat:{camera_id}:{primary.threat_type}",
                    camera_id=camera_id,
                    gps_lat=lat,
                    gps_lon=lon,
                    snapshot_path=paths["screenshot_path"],
                    bypass_cooldown=True,
                )

                if should_email and incident_payload is not None:
                    self._ensure_email_worker()
                    try:
                        self._email_queue.put_nowait({
                            "incident_id": inc_id,
                            "recipients": [self.recipient_email],
                            "subject": "URGENT: Wildlife Threat Detected – Immediate Attention Required",
                            "html_body": html_body,
                            "text_body": text_body,
                            "screenshot_path": paths["screenshot_path"],
                            "attempt": 1,
                        })
                    except queue.Full:
                        self._update_email_status(inc_id, "FAILED", "Email queue capacity reached")

                if broadcast_ws and incident_payload is not None:
                    self._broadcast_ws({
                        "type": "wildlife_threat",
                        "alert_level": primary.alert_level,
                        "incident": incident_payload,
                        "timestamp": ts_now.isoformat(),
                    })

        return {
            "alert_level": alert_level,
            "primary": primary,
            "incident": incident_payload,
        }

    @staticmethod
    def _broadcast_ws(payload: Dict[str, Any]) -> None:
        try:
            from services.camera_pipeline import pipeline_manager

            pipeline_manager.broadcast_ws_sync(payload)
        except Exception:
            pass

    @staticmethod
    def serialize_incident(row: WildlifeIncident) -> Dict[str, Any]:
        ts = row.timestamp
        ts_iso = (ts if ts.tzinfo else ts.replace(tzinfo=dt.timezone.utc)).isoformat() if ts else ""
        try:
            trk = json.loads(row.tracking_ids or "{}")
        except Exception:
            trk = {}
        return {
            "id": row.id,
            "incident_id": row.incident_id,
            "timestamp": ts_iso,
            "alert_level": row.alert_level,
            "threat_type": row.threat_type,
            "animal_species": row.animal_species,
            "confidence_score": round(float(row.confidence_score or 0.0), 4),
            "screenshot_path": row.screenshot_path,
            "pre_incident_path": row.pre_incident_path,
            "post_incident_path": row.post_incident_path,
            "video_clip_path": row.video_clip_path,
            "screenshot_url": f"/threats/incidents/{row.incident_id}/screenshot" if row.screenshot_path else None,
            "latitude": row.latitude,
            "longitude": row.longitude,
            "tracking_ids": trk,
            "description": row.description,
            "camera_id": row.camera_id,
            "email_status": row.email_status,
            "email_error": row.email_error,
            "incident_status": row.incident_status,
            "reviewed_by": row.reviewed_by,
            "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        }

    def get_live_summary(self) -> Dict[str, Any]:
        with self._lock:
            per_cam = list(self._live_status.values())
        rank = {"RED": 3, "YELLOW": 2, "GREEN": 1}
        current_level = "GREEN"
        active_desc = "No wildlife threat detected."
        for st in per_cam:
            if rank.get(st["alert_level"], 0) > rank.get(current_level, 0):
                current_level = st["alert_level"]
                active_desc = st.get("description") or active_desc

        _, _, user, pw = self.email_notifier._resolve_credentials()
        with session_scope() as db:
            total = db.query(WildlifeIncident).count()
            critical = db.query(WildlifeIncident).filter(WildlifeIncident.alert_level == "RED").count()
            open_cnt = db.query(WildlifeIncident).filter(WildlifeIncident.incident_status == "OPEN").count()
            sent_cnt = db.query(WildlifeIncident).filter(WildlifeIncident.email_status == "SENT").count()
            recent = db.query(WildlifeIncident).order_by(WildlifeIncident.timestamp.desc()).limit(15).all()
            recent_items = [self.serialize_incident(r) for r in recent]

        # If recent unreviewed critical incident happened within last 5 minutes, elevate status banner cleanly
        if recent_items and recent_items[0]["incident_status"] == "OPEN" and current_level == "GREEN":
            recent_ts = dt.datetime.fromisoformat(recent_items[0]["timestamp"].replace("Z", "+00:00"))
            if (dt.datetime.now(dt.timezone.utc) - recent_ts).total_seconds() < 300:
                current_level = recent_items[0]["alert_level"]
                active_desc = recent_items[0]["description"] or active_desc

        return {
            "alert_level": current_level,
            "status_description": active_desc,
            "total_incidents": total,
            "critical_incidents": critical,
            "open_incidents": open_cnt,
            "emails_sent": sent_cnt,
            "alert_recipient": self.recipient_email,
            "smtp_configured": bool(user and pw),
            "per_camera": per_cam,
            "recent_incidents": recent_items,
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }

    def configure_smtp(
        self,
        *,
        smtp_user: str,
        smtp_password: str,
        smtp_host: str = "smtp.gmail.com",
        smtp_port: int = 587,
        recipient_email: str = DEFAULT_THREAT_RECIPIENT,
        persist_to_env: bool = True,
        send_test: bool = True,
    ) -> Dict[str, Any]:
        """Configure Gmail/SMTP credentials safely in backend environment and optionally test delivery."""
        clean_user = smtp_user.strip()
        clean_pass = smtp_password.replace(" ", "").strip()
        clean_host = (smtp_host or "smtp.gmail.com").strip()
        clean_rec = (recipient_email or DEFAULT_THREAT_RECIPIENT).strip()
        if not clean_user or not clean_pass:
            raise ValueError("Both SMTP sender email (SMTP_USER) and App Password (SMTP_PASSWORD) are required.")
        if clean_user.startswith(("http://", "https://")) or "@" not in clean_user or "." not in clean_user.split("@")[-1]:
            raise ValueError("SMTP_USER must be a valid Gmail address (e.g. yourname@gmail.com), not a URL or API key.")

        os.environ["SMTP_HOST"] = clean_host
        os.environ["SMTP_PORT"] = str(int(smtp_port))
        os.environ["SMTP_USER"] = clean_user
        os.environ["SMTP_PASSWORD"] = clean_pass
        os.environ["THREAT_ALERT_EMAIL"] = clean_rec
        os.environ["ALERT_EMAIL_RECIPIENTS"] = clean_rec

        self.email_notifier.host = clean_host
        self.email_notifier.port = int(smtp_port)
        self.email_notifier.user = clean_user
        self.email_notifier.password = clean_pass
        self.email_notifier.is_configured = True

        if persist_to_env:
            env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
            if os.path.exists(env_path):
                updates = {
                    "SMTP_HOST": clean_host,
                    "SMTP_PORT": str(int(smtp_port)),
                    "SMTP_USER": clean_user,
                    "SMTP_PASSWORD": clean_pass,
                    "THREAT_ALERT_EMAIL": clean_rec,
                    "ALERT_EMAIL_RECIPIENTS": clean_rec,
                }
                with open(env_path, "r", encoding="utf-8") as f:
                    lines = f.read().splitlines()
                rem = dict(updates)
                new_lines: List[str] = []
                for line in lines:
                    replaced = False
                    for k, v in list(rem.items()):
                        if line.startswith(f"{k}="):
                            new_lines.append(f"{k}={v}")
                            rem.pop(k)
                            replaced = True
                            break
                    if not replaced:
                        new_lines.append(line)
                for k, v in rem.items():
                    new_lines.append(f"{k}={v}")
                with open(env_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(new_lines) + "\n")

        if send_test:
            res = self.send_test_threat_email()
            return {"smtp_configured": True, **res}

        return {"smtp_configured": True, "sent": False, "recipient": clean_rec, "error": None}

    def send_test_threat_email(self) -> Dict[str, Any]:
        """Dispatch a synchronous test threat alert email to verify Gmail SMTP credentials."""
        dummy = WildlifeIncident(
            incident_id=f"TEST-{uuid.uuid4().hex[:8].upper()}",
            timestamp=dt.datetime.now(dt.timezone.utc),
            alert_level="RED",
            threat_type="test_wildlife_threat_alert",
            animal_species="elephant",
            confidence_score=0.95,
            latitude=20.7804738,
            longitude=76.6780264,
            tracking_ids='{"person_ids": [1], "animal_ids": [2]}',
            description="Test alert triggered from Wildlife Protection & Threat Monitoring Dashboard.",
            camera_id="system_test",
            email_status="PENDING",
            incident_status="REVIEWED",
        )
        html_body, text_body = self._build_email_bodies(dummy)
        ok, err = self.email_notifier.send_html_alert(
            recipients=[self.recipient_email],
            subject="URGENT: Wildlife Threat Detected – Immediate Attention Required (TEST)",
            html_body=html_body,
            text_body=text_body,
        )
        return {
            "sent": ok,
            "recipient": self.recipient_email,
            "error": err,
        }


threat_service = ThreatMonitoringService()
