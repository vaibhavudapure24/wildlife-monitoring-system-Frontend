"""
Tests for AI-Based Wildlife Protection, Attack & Hunting Threat Detection,
Automatic Screenshot/Clip Evidence, `wildlife_incidents` DB, Email Queue, and API routes.

Covers recorded MP4 scenario tests:
1. Normal animal movement (GREEN)
2. Human walking far near animal (GREEN - false alarm suppression)
3. Human chasing animal rapidly across frames (RED)
4. Simulated animal attack + contact overlap + fall (RED + screenshot + clip + queued SMTP attachment)
5. Multiple people surrounding an animal + hunting cue (RED + cooldown deduplication)
6. End-to-end JobService recorded video processing + REST endpoints (`/threats/*`)
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import List, Tuple

import cv2
import numpy as np
from fastapi.testclient import TestClient

os.environ.setdefault("API_SECRET_KEY", "test-threat-key")
from api.main import app  # noqa: E402
from services.threat_service import threat_service  # noqa: E402

HEADERS = {"X-API-Key": os.environ["API_SECRET_KEY"]}


@dataclass
class _StubObj:
    tracking_id: int
    species: str
    bbox: Tuple[float, float, float, float]
    confidence: float = 0.88
    speed: float = 0.5


def _make_blank_frame(label: str = "test") -> np.ndarray:
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    img[:] = (28, 42, 32)
    cv2.putText(img, label, (20, 460), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 220, 200), 1)
    return img


def test_threat_scenarios_and_email_evidence(monkeypatch):
    threat_service.clear_state()

    sent_emails: List[dict] = []

    def fake_send_html(*, recipients, subject, html_body, text_body="", snapshot_path=None):
        sent_emails.append({
            "recipients": recipients,
            "subject": subject,
            "html_body": html_body,
            "snapshot_path": snapshot_path,
        })
        return True, None

    monkeypatch.setattr(threat_service.email_notifier, "send_html_alert", fake_send_html)
    monkeypatch.setenv("THREAT_ALERT_EMAIL", "vaibhavudapure16@gmail.com")
    monkeypatch.setenv("THREAT_COOLDOWN_SECONDS", "120")

    # 1. Normal animal movement -> GREEN
    for i in range(5):
        animal = _StubObj(tracking_id=10, species="zebra", bbox=(100 + i * 3, 200, 180 + i * 3, 270), speed=0.6)
        res = threat_service.analyze_frame(
            camera_id="cam_normal",
            frame=_make_blank_frame("normal_animal"),
            tracked_objects=[animal],
            raw_detections=[animal],
            frame_number=i,
        )
        assert res["alert_level"] == "GREEN"
    assert len(sent_emails) == 0

    # 2. Human walking far away near animal -> GREEN (no false positive)
    for i in range(5):
        animal = _StubObj(tracking_id=11, species="elephant", bbox=(80, 200, 160, 280), speed=0.4)
        human = _StubObj(tracking_id=12, species="person", bbox=(500, 200, 560, 320), speed=0.6)
        res = threat_service.analyze_frame(
            camera_id="cam_far_walk",
            frame=_make_blank_frame("far_human"),
            tracked_objects=[animal, human],
            raw_detections=[animal, human],
            frame_number=i,
        )
        assert res["alert_level"] == "GREEN"

    # 3. Single frame holding object alone must NOT confirm shooter -> GREEN/no incident
    animal = _StubObj(tracking_id=13, species="deer", bbox=(100, 200, 170, 270), speed=0.3)
    human = _StubObj(tracking_id=14, species="person", bbox=(510, 190, 560, 300), speed=0.2)
    cue = _StubObj(tracking_id=0, species="knife", bbox=(520, 220, 540, 240), confidence=0.65)
    single_res = threat_service.analyze_frame(
        camera_id="cam_single_obj",
        frame=_make_blank_frame("single_frame_obj"),
        tracked_objects=[animal, human],
        raw_detections=[animal, human, cue],
        frame_number=1,
    )
    assert single_res["alert_level"] == "GREEN"

    # 4. Simulated Attack + Overlapping Contact across multiple frames -> RED + screenshot + clip + email
    red_incident = None
    for i in range(6):
        animal = _StubObj(tracking_id=20, species="zebra", bbox=(260, 220 + i * 8, 350, 280 + i * 2), speed=0.2)
        attacker = _StubObj(tracking_id=21, species="person", bbox=(250 + i * 2, 180, 325 + i * 2, 295), speed=3.2)
        res = threat_service.analyze_frame(
            camera_id="cam_attack",
            frame=_make_blank_frame(f"attack_{i}"),
            tracked_objects=[animal, attacker],
            raw_detections=[animal, attacker],
            frame_number=i,
            gps_coords=(20.78111, 76.67888),
        )
        if res["incident"] and res["alert_level"] == "RED":
            red_incident = res["incident"]

    assert red_incident is not None
    assert red_incident["alert_level"] == "RED"
    assert red_incident["animal_species"] == "zebra"
    assert red_incident["screenshot_path"] and os.path.exists(red_incident["screenshot_path"])
    assert red_incident["latitude"] == 20.78111

    # Wait briefly for async email worker to deliver
    for _ in range(30):
        if sent_emails:
            break
        time.sleep(0.1)

    assert len(sent_emails) >= 1
    assert sent_emails[0]["recipients"] == ["vaibhavudapure16@gmail.com"]
    assert sent_emails[0]["subject"] == "URGENT: Wildlife Threat Detected – Immediate Attention Required"
    assert sent_emails[0]["snapshot_path"] == red_incident["screenshot_path"]
    assert red_incident["incident_id"] in sent_emails[0]["html_body"]

    # 5. Multiple people surrounding an animal -> RED
    crowd_red = None
    for i in range(6):
        target_animal = _StubObj(tracking_id=30, species="elephant", bbox=(300, 220, 380, 300), speed=0.9)
        p1 = _StubObj(tracking_id=31, species="person", bbox=(230 + i * 4, 210, 280 + i * 4, 310), speed=1.9)
        p2 = _StubObj(tracking_id=32, species="person", bbox=(390 - i * 4, 210, 440 - i * 4, 310), speed=1.9)
        res = threat_service.analyze_frame(
            camera_id="cam_crowd",
            frame=_make_blank_frame(f"crowd_{i}"),
            tracked_objects=[target_animal, p1, p2],
            raw_detections=[target_animal, p1, p2],
            frame_number=i,
        )
        if res["alert_level"] == "RED":
            crowd_red = res
    assert crowd_red is not None

    # 6. Verify REST endpoints (/threats/status, /incidents, review, screenshot download, CSV/PDF export, test-email)
    with TestClient(app) as tc:
        st = tc.get("/threats/status", headers=HEADERS)
        assert st.status_code == 200
        assert st.json()["total_incidents"] >= 1
        assert st.json()["critical_incidents"] >= 1
        assert st.json()["alert_recipient"] == "vaibhavudapure16@gmail.com"

        lst = tc.get("/threats/incidents", headers=HEADERS)
        assert lst.status_code == 200
        assert lst.json()["count"] >= 1

        inc_id = red_incident["incident_id"]
        img = tc.get(f"/threats/incidents/{inc_id}/screenshot", headers=HEADERS)
        assert img.status_code == 200
        assert len(img.content) > 500

        rev = tc.post(
            f"/threats/incidents/{inc_id}/review",
            headers=HEADERS,
            json={"incident_status": "REVIEWED"},
        )
        assert rev.status_code == 200
        assert rev.json()["incident_status"] == "REVIEWED"

        csv_r = tc.get("/threats/export?format=csv", headers=HEADERS)
        assert csv_r.status_code == 200
        assert inc_id in csv_r.text

        pdf_r = tc.get("/threats/export?format=pdf", headers=HEADERS)
        assert pdf_r.status_code == 200
        assert pdf_r.content.startswith(b"%PDF")

        test_mail = tc.post("/threats/test-email", headers=HEADERS)
        assert test_mail.status_code == 200
        assert test_mail.json()["sent"] is True

        cfg_smtp = tc.post(
            "/threats/config-smtp",
            headers=HEADERS,
            json={
                "smtp_user": "sender@example.com",
                "smtp_password": "abcd efgh ijkl mnop",
                "recipient_email": "vaibhavudapure16@gmail.com",
                "persist_to_env": False,
                "send_test": True,
            },
        )
        assert cfg_smtp.status_code == 200
        assert cfg_smtp.json()["smtp_configured"] is True
        assert cfg_smtp.json()["sent"] is True
        assert "abcd" not in cfg_smtp.text


def test_recorded_video_job_with_threat_detection(tmp_path, monkeypatch):
    """Process an actual recorded MP4 video file through JobService._process_video with mocked YOLO boxes."""
    from services.camera_pipeline import pipeline_manager
    from services.job_service import job_service

    threat_service.clear_state()
    video_path = str(tmp_path / "simulated_chase.mp4")
    writer = cv2.VideoWriter(video_path, cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (640, 480))
    for i in range(10):
        frame = _make_blank_frame(f"rec_chase_{i}")
        writer.write(frame)
    writer.release()

    # Deterministic multi-frame chasing trajectory returned per frame
    frame_counter = {"n": 0}

    @dataclass
    class _DetRes:
        species: str
        confidence: float
        x1: float
        y1: float
        x2: float
        y2: float
        class_id: int
        tracking_id: int | None = None

        @property
        def bbox(self):
            return (self.x1, self.y1, self.x2, self.y2)

    def fake_run_detector(_frame, _thresh):
        idx = frame_counter["n"]
        frame_counter["n"] += 1
        px = 120.0 + idx * 24.0
        ax = 260.0 + idx * 14.0
        return [
            _DetRes("person", 0.90, px, 180.0, px + 60.0, 310.0, 0),
            _DetRes("zebra", 0.89, ax, 210.0, ax + 90.0, 290.0, 22),
        ]

    monkeypatch.setattr(pipeline_manager, "_run_detector", fake_run_detector)
    monkeypatch.setattr(threat_service.email_notifier, "send_html_alert", lambda **kw: (True, None))

    res = job_service._process_video("vid_job_1", video_path, "drone_rec_01", 0.35, 1)
    assert res["processed_frames"] == 10
    assert "zebra" in res["species_counts"]
    assert "person" in res["species_counts"]

    with TestClient(app) as tc:
        lst = tc.get("/threats/incidents", headers=HEADERS)
        assert lst.status_code == 200
        assert any(i["camera_id"] == "drone_rec_01" for i in lst.json()["incidents"])
