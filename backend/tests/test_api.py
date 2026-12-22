import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from starlette.testclient import TestClient
from api.dependencies import get_expected_api_key
from api.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-API-Key": get_expected_api_key()}


def test_api_docs():
    response = client.get("/docs")
    assert response.status_code == 200


def test_api_health():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "device" in data
    assert data["service"] == "AI Wildlife Animal Monitoring Backend"


def test_api_auth_enforcement():
    assert client.get("/auth/verify").status_code in (401, 403)
    assert client.get("/overview").status_code in (401, 403)
    ok = client.get("/auth/verify", headers=AUTH_HEADERS)
    assert ok.status_code == 200
    assert ok.json()["authenticated"] is True


def test_api_live():
    response = client.get("/live", headers=AUTH_HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "online"


def test_api_history():
    response = client.get("/history", headers=AUTH_HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert "detections" in data


def test_api_reports_list():
    response = client.get("/report", headers=AUTH_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, (list, dict))
    if isinstance(body, dict):
        assert "reports" in body


def test_api_bms_and_system_status():
    bms = client.get("/bms/telemetry", headers=AUTH_HEADERS)
    assert bms.status_code == 200
    bms_data = bms.json()
    assert bms_data["is_simulated"] is True
    assert "pack" in bms_data

    hw = client.post(
        "/bms/ingest",
        headers=AUTH_HEADERS,
        json={
            "device_id": "esp32s3-pytest",
            "cells_v": [3.91, 3.9, 3.92, 3.91],
            "current_a": 12.0,
            "soc_pct": 80.0,
            "temperatures_c": {"bq76930_ic": 33.0},
        },
    )
    assert hw.status_code == 200
    assert hw.json()["is_simulated"] is False

    # Restore simulator for normal state
    client.post("/bms/simulator", headers=AUTH_HEADERS, json={"enabled": True, "reset": True})

    sys_status = client.get("/system/status", headers=AUTH_HEADERS)
    assert sys_status.status_code == 200
    assert "modules" in sys_status.json()


def test_api_track_endpoint():
    payload = {
        "tracker_type": "bytetrack",
        "camera_id": "test_cam",
        "detections": [
            {
                "class_id": 0,
                "species": "elephant",
                "confidence": 0.88,
                "x1": 100,
                "y1": 100,
                "x2": 250,
                "y2": 250,
            }
        ],
    }
    response = client.post("/track", json=payload, headers=AUTH_HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert data["tracker"] == "bytetrack"
    assert "tracks" in data


def test_api_anomaly_endpoint():
    payload = {
        "features": [1.2, 0.1, 0.2, 0.05, 0.0, 0.0, 0.8, 10.0],
        "animal_id": 1,
    }
    response = client.post("/anomaly", json=payload, headers=AUTH_HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
