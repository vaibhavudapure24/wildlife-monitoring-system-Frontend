"""
Comprehensive httpx + pytest integration suite covering every endpoint in the
AI Wildlife Monitoring & Drone BMS FastAPI backend (with mocked YOLO inference).
"""

from __future__ import annotations

import os
import sys
import time
from typing import List, Tuple
from unittest.mock import MagicMock, patch

import cv2
import httpx
import numpy as np
import pytest
from starlette.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from api.main import create_app
from database.database import session_scope
from database.models import User
from detection.detector import DetectionResult
from services.alert_service import alert_service
from services.auth_service import hash_password
from services.bms_service import bms_service, estimate_soc_hybrid
from services.camera_pipeline import pipeline_manager


class _MockDetector:
    """Fast deterministic mock replacement for AnimalDetector in unit tests."""

    def detect(
        self,
        frame: np.ndarray,
        confidence_threshold: float = 0.40,
        frame_number: int = 0,
        timestamp: float = 0.0,
    ) -> List[DetectionResult]:
        _ = frame, frame_number, timestamp
        return [
            DetectionResult.create(
                class_id=20,
                species="elephant",
                confidence=max(0.91, confidence_threshold),
                bbox=(40.0, 50.0, 180.0, 210.0),
            )
        ]


def _make_jpeg_bytes(width: int = 320, height: int = 240) -> bytes:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.rectangle(img, (40, 50), (180, 210), (120, 180, 200), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


@pytest.fixture(scope="module")
def app_and_tokens():
    mock_det = _MockDetector()
    with patch.object(pipeline_manager, "startup_load", return_value=None):
        test_app = create_app()
        pipeline_manager.detector = mock_det
        with TestClient(test_app) as tc:
            pipeline_manager.detector = mock_det
            admin_pw = os.environ["ADMIN_DEFAULT_PASSWORD"]
            viewer_pw = os.environ["VIEWER_DEFAULT_PASSWORD"]
            with session_scope() as db:
                for uname, role, pw in (("pytest_admin", "admin", admin_pw), ("pytest_viewer", "viewer", viewer_pw)):
                    u = db.query(User).filter(User.username == uname).first()
                    if u is None:
                        db.add(User(username=uname, email=f"{uname}@test.local", hashed_password=hash_password(pw), role=role, is_active=True))
                    else:
                        u.hashed_password = hash_password(pw)
                        u.role = role
                        u.is_active = True
            admin_resp = tc.post("/auth/login", json={"username": "pytest_admin", "password": admin_pw})
            assert admin_resp.status_code == 200, admin_resp.text
            viewer_resp = tc.post("/auth/login", json={"username": "pytest_viewer", "password": viewer_pw})
            assert viewer_resp.status_code == 200, viewer_resp.text
            yield {
                "app": test_app,
                "tc": tc,
                "admin_headers": {"Authorization": f"Bearer {admin_resp.json()['access_token']}"},
                "viewer_headers": {"Authorization": f"Bearer {viewer_resp.json()['access_token']}"},
                "api_key": os.environ["API_SECRET_KEY"],
            }


def test_health_docs_and_error_format(app_and_tokens):
    tc = app_and_tokens["tc"]
    assert tc.get("/health").status_code == 200
    assert tc.get("/docs").status_code == 200

    # Consistent JSON error envelope on unauthorized & 404
    unauth = tc.get("/models")
    assert unauth.status_code == 401
    err_body = unauth.json()
    assert err_body["error"] is True
    assert err_body["status_code"] == 401
    assert "message" in err_body

    not_found = tc.get("/animals/99999999", headers=app_and_tokens["viewer_headers"])
    assert not_found.status_code == 404
    assert not_found.json()["error"] is True


def test_jwt_rbac_admin_vs_viewer(app_and_tokens):
    tc = app_and_tokens["tc"]
    me_admin = tc.get("/auth/me", headers=app_and_tokens["admin_headers"])
    assert me_admin.status_code == 200
    assert me_admin.json()["role"] == "admin"

    # Viewer cannot mutate admin-only thresholds
    forbidden = tc.put(
        "/battery/thresholds",
        headers=app_and_tokens["viewer_headers"],
        json={"otp_c": 58.0},
    )
    assert forbidden.status_code == 403

    # Admin can update and restore thresholds
    allowed = tc.put(
        "/battery/thresholds",
        headers=app_and_tokens["admin_headers"],
        json={"otp_c": 55.0, "ovp_v": 4.30, "uvp_v": 2.40, "imbalance_v": 0.30},
    )
    assert allowed.status_code == 200
    assert allowed.json()["thresholds"]["otp_c"] == 55.0


@pytest.mark.anyio
async def test_httpx_async_detect_upload_jobs_and_track(app_and_tokens):
    transport = httpx.ASGITransport(app=app_and_tokens["app"])
    headers = app_and_tokens["admin_headers"]
    jpg = _make_jpeg_bytes()

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        # POST /detect
        det_res = await ac.post(
            "/detect?conf=0.35",
            headers=headers,
            files={"file": ("wildlife_test.jpg", jpg, "image/jpeg")},
        )
        assert det_res.status_code == 200, det_res.text
        det_json = det_res.json()
        assert det_json["count"] == 1
        assert det_json["detections"][0]["species"] == "elephant"
        assert det_json["annotated_image_b64"] is not None

        # Disallowed file extension rejected on /upload
        bad_up = await ac.post(
            "/upload",
            headers=headers,
            files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
        )
        assert bad_up.status_code == 400

        # Valid async /upload -> poll /jobs/{id}
        up_res = await ac.post(
            "/upload?conf=0.4",
            headers=headers,
            files={"file": ("async_sample.jpg", jpg, "image/jpeg")},
        )
        assert up_res.status_code == 202, up_res.text
        job_id = up_res.json()["job_id"]

        final_job = None
        for _ in range(30):
            jr = await ac.get(f"/jobs/{job_id}", headers=headers)
            assert jr.status_code == 200
            final_job = jr.json()
            if final_job["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert final_job is not None
        assert final_job["status"] == "completed", final_job
        assert final_job["result"]["count"] == 1

        # Video upload job (/upload with real sample.mp4 video)
        if os.path.exists("datasets/sample_videos/sample.mp4"):
            with open("datasets/sample_videos/sample.mp4", "rb") as vf:
                vid_up = await ac.post(
                    "/upload?conf=0.25&frame_skip=5",
                    headers=headers,
                    files={"file": ("sample.mp4", vf.read(), "video/mp4")},
                )
            assert vid_up.status_code == 202, vid_up.text
            vid_jid = vid_up.json()["job_id"]
            vid_job = None
            for _ in range(40):
                vr = await ac.get(f"/jobs/{vid_jid}", headers=headers)
                assert vr.status_code == 200
                vid_job = vr.json()
                if vid_job["status"] in ("completed", "failed"):
                    break
                time.sleep(0.05)
            assert vid_job is not None
            assert vid_job["status"] == "completed", vid_job
            assert vid_job["result"]["processed_frames"] >= 1

        # POST /track (persistent ByteTrack over multi-frame sequence)
        for idx in range(3):
            x_shift = idx * 12
            tr_res = await ac.post(
                f"/track?camera_id=pytest_track_cam&frame_number={idx}&meters_per_pixel=0.1",
                headers=headers,
                json={
                    "detections": [
                        {
                            "species": "elephant",
                            "confidence": 0.90,
                            "bbox": [50 + x_shift, 60, 170 + x_shift, 190],
                        }
                    ]
                },
            )
            assert tr_res.status_code == 200, tr_res.text
            tr_json = tr_res.json()
            assert tr_json["tracker"] == "bytetrack"

        # GET /track/{animal_id} if tracked
        tracks_list = tr_json.get("tracked", [])
        if tracks_list:
            tid = tracks_list[0]["tracking_id"]
            gt_res = await ac.get(f"/track/{tid}", headers=headers)
            assert gt_res.status_code == 200
            assert gt_res.json()["tracking_id"] == tid
            assert gt_res.json()["trail_points"] >= 1


def test_cameras_crud_geofence_and_mjpeg_live(app_and_tokens):
    tc = app_and_tokens["tc"]
    headers = app_and_tokens["admin_headers"]
    cam_id = f"pytest_cam_{int(time.time())}"

    # Ensure sample image folder exists or create dummy temp dir
    sample_dir = "outputs/pytest_cam_frames"
    os.makedirs(sample_dir, exist_ok=True)
    with open(os.path.join(sample_dir, "frame_001.jpg"), "wb") as f:
        f.write(_make_jpeg_bytes())

    create_res = tc.post(
        "/cameras",
        headers=headers,
        json={
            "camera_id": cam_id,
            "name": "Pytest Patrol Cam",
            "camera_type": "image_folder",
            "url": sample_dir,
            "fps": 10.0,
            "meters_per_pixel": 0.08,
        },
    )
    assert create_res.status_code == 201, create_res.text
    assert create_res.json()["camera_id"] == cam_id

    assert tc.get("/cameras", headers=headers).status_code == 200
    assert tc.get(f"/cameras/{cam_id}", headers=headers).status_code == 200
    upd = tc.put(f"/cameras/{cam_id}", headers=headers, json={"name": "Updated Pytest Cam"})
    assert upd.status_code == 200 and upd.json()["name"] == "Updated Pytest Cam"

    # MJPEG stream check (capped at 1 frame for test completion)
    live_mjpeg = tc.get(f"/live?camera_id={cam_id}&max_frames=1", headers=headers)
    assert live_mjpeg.status_code == 200
    assert "multipart/x-mixed-replace" in live_mjpeg.headers["content-type"]
    assert b"--frame" in live_mjpeg.content

    assert tc.post(f"/cameras/{cam_id}/start", headers=headers).status_code == 200
    time.sleep(0.15)
    assert tc.post(f"/cameras/{cam_id}/stop", headers=headers).status_code == 200
    assert tc.delete(f"/cameras/{cam_id}", headers=headers).status_code == 200

    # Geofence CRUD
    gf_name = f"pytest_zone_{int(time.time())}"
    gf_create = tc.post(
        "/geofences",
        headers=headers,
        json={"name": gf_name, "zone_type": "perimeter", "polygon": [[0, 0], [500, 0], [500, 500], [0, 500]]},
    )
    assert gf_create.status_code == 201
    gf_id = gf_create.json()["id"]
    assert tc.get("/geofences", headers=headers).status_code == 200
    assert tc.delete(f"/geofences/{gf_id}", headers=headers).status_code == 200


def test_behavior_anomaly_history_animals_and_alerts(app_and_tokens):
    tc = app_and_tokens["tc"]
    headers = app_and_tokens["admin_headers"]

    beh_get = tc.get("/behavior?speed_mps=6.2", headers=headers)
    assert beh_get.status_code == 200
    assert beh_get.json()["method"] in ("rule_based", "model")

    beh_post = tc.post("/behavior", headers=headers, json={"tracking_id": 77, "speed_mps": 1.4, "bbox": [10, 10, 80, 90]})
    assert beh_post.status_code == 200
    assert beh_post.json()["method"] in ("rule_based", "model")

    anom_get = tc.get("/anomaly?inactivity_seconds=220&behavior_type=walking", headers=headers)
    assert anom_get.status_code == 200
    assert anom_get.json()["is_anomaly"] is True
    assert anom_get.json()["anomaly_type"] == "PROLONGED_INACTIVITY"
    assert anom_get.json()["method"] in ("rule_based", "model")

    anom_post = tc.post("/anomaly", headers=headers, json={"speed_history": [1.0, 1.2, 1.1], "aspect_ratios": [1.1, 1.2, 1.1]})
    assert anom_post.status_code == 200
    assert anom_post.json()["method"] in ("rule_based", "model")

    for cat in ("detections", "behavior", "health", "anomalies", "alerts", "battery", "jobs"):
        h = tc.get(f"/history?category={cat}&page=1&page_size=5", headers=headers)
        assert h.status_code == 200
        assert h.json()["page"] == 1
        assert "items" in h.json()

    ev = tc.get("/evidence?evidence_type=all", headers=headers)
    assert ev.status_code == 200
    assert "evidence" in ev.json() and "summary" in ev.json()

    rec = tc.get("/records", headers=headers)
    assert rec.status_code == 200
    assert "counts" in rec.json() and "detections" in rec.json()["counts"]

    animals = tc.get("/animals", headers=headers)
    assert animals.status_code == 200
    if animals.json()["animals"]:
        aid = animals.json()["animals"][0]["id"]
        prof = tc.get(f"/animals/{aid}", headers=headers)
        assert prof.status_code == 200
        assert "animal" in prof.json() and "detections" in prof.json()

    # Alerts & cooldown + notifications test
    alert_service.clear_cooldowns()
    raised = alert_service.raise_alert(
        alert_type="geofence_escape",
        severity="high",
        message="Pytest fence boundary alert",
        entity_key="pytest_alert",
    )
    assert raised is not None
    suppressed = alert_service.raise_alert(
        alert_type="geofence_escape",
        severity="high",
        message="Duplicate inside cooldown",
        entity_key="pytest_alert",
    )
    assert suppressed is None  # Cooldown suppresses spam

    alerts_res = tc.get("/alerts", headers=headers)
    assert alerts_res.status_code == 200
    ack = tc.post(f"/alerts/{raised['id']}/ack", headers=headers)
    assert ack.status_code == 200
    assert ack.json()["acknowledged"] is True

    for ch in ("email", "telegram", "sms"):
        nt = tc.post(f"/notifications/test/{ch}", headers=headers)
        assert nt.status_code == 200
        assert nt.json()["channel"] == ch
    assert tc.post("/notifications/test/pigeon", headers=headers).status_code == 400


def test_reports_models_and_training(app_and_tokens):
    tc = app_and_tokens["tc"]
    headers = app_and_tokens["admin_headers"]

    rep_post = tc.post("/report?report_type=daily&report_format=csv", headers=headers)
    assert rep_post.status_code == 200
    assert os.path.exists(rep_post.json()["file_path"])

    rep_list = tc.get("/report", headers=headers)
    assert rep_list.status_code == 200
    reports = rep_list.json()["reports"]
    assert len(reports) >= 1
    dl = tc.get(f"/report/{reports[0]['id']}/download", headers=headers)
    assert dl.status_code == 200

    assert tc.get("/report/scheduler", headers=headers).status_code == 200

    # Models
    models = tc.get("/models", headers=headers)
    assert models.status_code == 200
    assert "available_weights" in models.json()

    missing_act = tc.post("/models/activate", headers=headers, json={"model_path": "models/nonexistent.pt"})
    assert missing_act.status_code == 404

    with patch.object(pipeline_manager, "activate_model", return_value={"status": "activated", "active_model_path": "models/yolo11n.pt"}):
        ok_act = tc.post("/models/activate", headers=headers, json={"model_path": "models/yolo11n.pt"})
        assert ok_act.status_code == 200
        assert ok_act.json()["status"] == "activated"

    # Training status & mocked start
    assert tc.get("/training/status", headers=headers).status_code == 200
    bad_train = tc.post("/training/start", headers=headers, json={"data_yaml": "missing_data.yaml"})
    assert bad_train.status_code == 400

    dummy_yaml = "outputs/pytest_data.yaml"
    with open(dummy_yaml, "w", encoding="utf-8") as f:
        f.write("path: datasets\ntrain: images/train\nval: images/val\nnames: {0: elephant}\n")
    fake_proc = MagicMock()
    fake_proc.pid = 42424
    fake_proc.poll.return_value = 0
    with patch("api.routers.reports_models.subprocess.Popen", return_value=fake_proc):
        tr_start = tc.post("/training/start", headers=headers, json={"data_yaml": dummy_yaml, "epochs": 2})
        assert tr_start.status_code == 200
        assert tr_start.json()["pid"] == 42424


def test_bms_endurance_drone_and_websockets(app_and_tokens):
    tc = app_and_tokens["tc"]
    headers = app_and_tokens["admin_headers"]

    # Reset simulator first and verify "simulated": true
    tc.post("/bms/simulator", headers=headers, json={"enabled": True, "reset": True})
    sim_latest = tc.get("/battery/latest", headers=headers)
    assert sim_latest.status_code == 200
    assert sim_latest.json()["simulated"] is True

    # Test SoC fallback (Coulomb + OCV)
    est_ocv, method_ocv = estimate_soc_hybrid([3.85, 3.85, 3.85, 3.85], current_a=12.0)
    assert method_ocv == "voltage_lookup" and 65.0 <= est_ocv <= 75.0
    est_cc, method_cc = estimate_soc_hybrid([3.85, 3.85, 3.85, 3.85], current_a=10.0, prev_soc=80.0, dt_sec=36.0)
    assert "coulomb_counting" in method_cc and est_cc < 80.0

    # Ingest real hardware ESP32-S3 payload triggering OTP breach (>55C) & omit soc to exercise fallback
    alert_service.clear_cooldowns()
    ingest = tc.post(
        "/battery/telemetry",
        headers=headers,
        json={
            "device_id": "esp32s3-test-hw",
            "cells_v": [3.84, 3.85, 3.83, 3.84],
            "current_a": 15.2,
            "temperatures_c": {"bq76930_ic": 34.0, "cell_bank_a": 57.5, "mosfet": 42.0},
            "balancing_channels": [False, True, False, False],
        },
    )
    assert ingest.status_code == 200, ingest.text
    ing_json = ingest.json()
    assert ing_json["simulated"] is False
    assert ing_json["protections"]["otp"] is True
    assert len(ing_json["alerts_triggered"]) >= 1

    assert tc.get("/battery/history?limit=10", headers=headers).status_code == 200
    assert tc.get("/battery/thresholds", headers=headers).status_code == 200

    # Endurance estimate
    end = tc.get("/endurance/estimate?payload=0.5&speed=12&wind=2&soc=80", headers=headers)
    assert end.status_code == 200
    end_json = end.json()
    assert end_json["total_flight_time_min"] > 0
    assert end_json["estimated_range_km"] >= 0
    assert "formula" in end_json

    # Drone position & optional unimplemented MAVLink 501
    pos = tc.post("/drone/position", headers=headers, json={"lat": 20.781, "lon": 76.679, "alt": 85.0, "speed": 9.2})
    assert pos.status_code == 200
    assert pos.json()["drone"]["latitude"] == 20.781
    assert tc.post("/drone/mavlink/command", headers=headers).status_code == 501

    # Restore simulator
    tc.post("/bms/simulator", headers=headers, json={"enabled": True, "reset": True})

    # WebSockets (/ws/telemetry & /ws/detections)
    api_key = app_and_tokens["api_key"]
    with tc.websocket_connect(f"/ws/telemetry?api_key={api_key}") as ws_tel:
        msg = ws_tel.receive_json()
        assert "pack" in msg and "simulated" in msg

    with tc.websocket_connect(f"/ws/detections?api_key={api_key}") as ws_det:
        ws_det.send_text("ping")
