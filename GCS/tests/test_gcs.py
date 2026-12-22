"""
Unit and API integration tests for the Ground Control Station (GCS) module.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
for p in (str(_REPO_ROOT), str(_BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("API_SECRET_KEY", "gcs-test-secret-key")
os.environ.setdefault("DATABASE_URL", "sqlite:////tmp/wildlife_gcs_test.db")

from api.main import app  # noqa: E402
from GCS.backend.bms_adapter import build_gcs_battery_snapshot  # noqa: E402
from GCS.backend.safety_guard import SafetyGuard  # noqa: E402
from GCS.backend.wildlife_bridge import filter_wildlife_detections, is_wildlife_species  # noqa: E402

AUTH_HEADERS = {"X-API-Key": os.environ["API_SECRET_KEY"]}


def test_safety_guard_blocks_disconnected_and_unconfirmed():
    guard = SafetyGuard()
    ok, msg, _ = guard.validate_command(
        command="ARM",
        confirmed=True,
        telemetry_connected=False,
        is_simulated=True,
        allow_simulation_execution=True,
    )
    assert not ok
    assert "disconnected" in msg.lower()

    ok2, msg2, _ = guard.validate_command(
        command="ARM",
        confirmed=False,
        telemetry_connected=True,
        is_simulated=True,
        allow_simulation_execution=True,
    )
    assert not ok2
    assert "confirmation" in msg2.lower()


def test_safety_guard_never_sends_hardware_in_simulation_or_locked():
    guard = SafetyGuard()
    ok, _, target = guard.validate_command(
        command="TAKEOFF",
        confirmed=True,
        telemetry_connected=True,
        is_simulated=True,
        allow_simulation_execution=True,
        altitude_m=30.0,
    )
    assert ok and target == "SIMULATION"

    ok_blocked, _, _ = guard.validate_command(
        command="TAKEOFF",
        confirmed=True,
        telemetry_connected=True,
        is_simulated=True,
        allow_simulation_execution=False,
        altitude_m=30.0,
    )
    assert not ok_blocked

    # Hardware mode with lock enabled -> blocked
    ok_hw, msg_hw, _ = guard.validate_command(
        command="ARM",
        confirmed=True,
        telemetry_connected=True,
        is_simulated=False,
        allow_simulation_execution=False,
    )
    assert not ok_hw
    assert "lock" in msg_hw.lower()

    # Hardware mode with explicit operator authorization -> allowed
    guard.update_config({"hardware_control_enabled": True})
    ok_hw2, _, target_hw = guard.validate_command(
        command="ARM",
        confirmed=True,
        telemetry_connected=True,
        is_simulated=False,
        allow_simulation_execution=False,
    )
    assert ok_hw2 and target_hw == "HARDWARE"


def test_battery_adapter_never_fabricates_cells():
    telem_no_cells = {
        "simulated": False,
        "mavlink_battery": {
            "voltage_v": 15.2,
            "current_a": 12.0,
            "soc_pct": 65.0,
            "cells_v": None,
            "temperature_c": 36.0,
        },
    }
    snap = build_gcs_battery_snapshot(telem_no_cells)
    assert snap["spec"]["configuration"] == "4S2P"
    assert snap["spec"]["capacity_ah"] == 10.0
    assert snap["cells_v"] is None
    assert snap["cell_telemetry_available"] is False


def test_wildlife_only_filter_excludes_humans():
    assert is_wildlife_species("elephant") is True
    assert is_wildlife_species("tiger") is True
    assert is_wildlife_species("person") is False
    assert is_wildlife_species("car") is False

    filtered = filter_wildlife_detections([
        {"species": "person", "confidence": 0.99},
        {"species": "elephant", "confidence": 0.91},
        {"species": "car", "confidence": 0.85},
    ])
    assert len(filtered) == 1
    assert filtered[0]["species"] == "elephant"


def test_gcs_api_end_to_end_simulation_and_mission():
    with TestClient(app) as tc:
        # 1. State endpoint
        st = tc.get("/gcs/state", headers=AUTH_HEADERS)
        assert st.status_code == 200
        body = st.json()
        assert body["telemetry"]["mode"] == "SIMULATION"
        assert body["telemetry"]["simulated"] is True

        # 2. Simulated critical command without confirmation -> 403
        rej = tc.post("/gcs/command", headers=AUTH_HEADERS, json={"command": "ARM", "confirmed": False})
        assert rej.status_code == 403

        # 3. Valid simulated command -> 200 (SIMULATION)
        arm = tc.post("/gcs/command", headers=AUTH_HEADERS, json={"command": "ARM", "confirmed": True})
        assert arm.status_code == 200
        assert arm.json()["execution_mode"] == "SIMULATION"
        assert arm.json()["real_hardware_commanded"] is False

        # 4. Upload invalid altitude waypoint -> 400
        bad_wp = tc.post(
            "/gcs/mission/upload",
            headers=AUTH_HEADERS,
            json={
                "name": "Bad Mission",
                "waypoints": [{"lat": 20.7805, "lon": 76.6780, "alt_m": 300.0, "speed_mps": 8.0}],
            },
        )
        assert bad_wp.status_code == 400

        # 5. Upload valid mission, start, and pause
        good_wp = tc.post(
            "/gcs/mission/upload",
            headers=AUTH_HEADERS,
            json={
                "name": "Wildlife Sector A",
                "rtl_on_complete": True,
                "waypoints": [
                    {"lat": 20.7810, "lon": 76.6782, "alt_m": 45.0, "speed_mps": 8.0, "action": "WAYPOINT"},
                    {"lat": 20.7812, "lon": 76.6786, "alt_m": 50.0, "speed_mps": 8.0, "action": "LOITER", "hold_seconds": 5},
                ],
            },
        )
        assert good_wp.status_code == 200
        mid = good_wp.json()["mission"]["id"]
        assert tc.post(f"/gcs/mission/{mid}/start", headers=AUTH_HEADERS).status_code == 200
        assert tc.post(f"/gcs/mission/{mid}/pause", headers=AUTH_HEADERS).status_code == 200

        # 6. Simulate wildlife detection + query wildlife analytics
        sim_w = tc.post("/gcs/wildlife/simulate", headers=AUTH_HEADERS, json={"species": "elephant", "confidence": 0.94, "count": 1})
        assert sim_w.status_code == 200
        w_res = tc.get("/gcs/wildlife", headers=AUTH_HEADERS)
        assert w_res.status_code == 200
        assert w_res.json()["total_wildlife_detections"] >= 1

        # 7. Fault injection & logs + disconnect/reconnect test
        assert tc.post("/gcs/simulator/fault", headers=AUTH_HEADERS, json={"fault": "low_battery"}).status_code == 200
        st_fault = tc.get("/gcs/state", headers=AUTH_HEADERS).json()
        assert any(a["code"] == "LOW_BATTERY" for a in st_fault["alerts"])
        assert tc.post("/gcs/simulator/fault", headers=AUTH_HEADERS, json={"fault": None}).status_code == 200

        assert tc.post("/gcs/disconnect", headers=AUTH_HEADERS).status_code == 200
        st_disc = tc.get("/gcs/state", headers=AUTH_HEADERS).json()
        assert st_disc["telemetry"]["connected"] is False
        assert tc.post("/gcs/connect", headers=AUTH_HEADERS, json={"transport": "simulation"}).status_code == 200

        logs = tc.get("/gcs/logs", headers=AUTH_HEADERS)
        assert logs.status_code == 200
        assert len(logs.json()["commands"]) >= 1

        # 8. ROS 2 workspace status, diagnostics, and package manifest checks
        r_status = tc.get("/gcs/ros2/status", headers=AUTH_HEADERS)
        assert r_status.status_code == 200
        assert len(r_status.json()["workspace_packages"]) == 11

        r_diag = tc.get("/gcs/ros2/diagnostics", headers=AUTH_HEADERS)
        assert r_diag.status_code == 200
        assert "enu_frame" in r_diag.json()
        assert "map" in r_diag.json()["tf_frames"]


def test_ros2_workspace_manifests_and_python_syntax():
    import py_compile

    ws_src = _REPO_ROOT / "GCS" / "ros2_ws" / "src"
    expected_pkgs = {
        "wildlife_gcs_msgs",
        "wildlife_gcs_bringup",
        "drone_telemetry",
        "drone_control",
        "drone_navigation",
        "drone_mission_planner",
        "drone_camera",
        "wildlife_detection",
        "battery_monitor",
        "drone_mapping",
        "drone_diagnostics",
        "drone_simulation",
    }
    present = {p.name for p in ws_src.iterdir() if p.is_dir()}
    assert expected_pkgs.issubset(present)
    for pkg in expected_pkgs:
        assert (ws_src / pkg / "package.xml").is_file(), f"Missing package.xml in {pkg}"
    for py_file in ws_src.rglob("*.py"):
        py_compile.compile(str(py_file), doraise=True)


def test_ground_georeference_and_ai_models_loaded():
    from detection.georeference import project_bbox_to_ground_gps

    proj = project_bbox_to_ground_gps(
        bbox=[540.0, 280.0, 740.0, 480.0],
        image_width=1280,
        image_height=720,
        uav_lat=20.7804738,
        uav_lon=76.6780264,
        rel_alt_m=60.0,
        heading_deg=0.0,
        gimbal_pitch_deg=-45.0,
    )
    assert proj["target_lat"] > 20.7804738  # Facing North (heading=0), target is North of UAV
    assert 20.0 < proj["ground_distance_m"] < 200.0

    with TestClient(app) as tc:
        g = tc.post("/gcs/georeference", headers=AUTH_HEADERS, json={"bbox": [520, 260, 760, 500], "gimbal_pitch_deg": -45})
        assert g.status_code == 200
        assert "ground_gps" in g.json()

        ds = tc.get("/training/datasets", headers=AUTH_HEADERS)
        assert ds.status_code == 200
        info = ds.json()
        assert info["behavior_model"]["is_trained"] is True
        assert info["behavior_model"]["mode"] == "model"
        assert info["anomaly_models"]["isolation_forest_loaded"] is True
        assert info["anomaly_models"]["autoencoder_loaded"] is True
