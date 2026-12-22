"""
Tests for DroneAI Assistant Chatbot (telemetry, 4S2P battery, wildlife DB, ROS 2, RAG, SSE stream, memory).
"""

from __future__ import annotations

import os
from fastapi.testclient import TestClient

os.environ.setdefault("API_SECRET_KEY", "test-chatbot-key")
from api.main import app  # noqa: E402

HEADERS = {"X-API-Key": os.environ["API_SECRET_KEY"]}


def test_chatbot_status_and_question_answering():
    with TestClient(app) as tc:
        st = tc.get("/api/chatbot/status", headers=HEADERS)
        assert st.status_code == 200
        sdata = st.json()
        assert sdata["name"] == "DroneAI Assistant"
        assert sdata["rag_indexed_chunks"] > 0

        # 1. Telemetry Q&A
        r1 = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "What is the current drone altitude and GPS location?", "session_id": "pytest_chat"})
        assert r1.status_code == 200
        d1 = r1.json()
        assert "SIMULATION" in d1["reply"] or "unavailable" in d1["reply"].lower()
        assert d1["telemetry_timestamp"] is not None

        # 2. Battery Q&A (separates measured vs estimated)
        r2 = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "What is my 4S2P battery voltage and remaining flight time?", "session_id": "pytest_chat"})
        assert r2.status_code == 200
        assert "Measured Telemetry" in r2.json()["reply"]
        assert "Estimated Values" in r2.json()["reply"]

        # 3. ROS 2 Diagnostics Q&A
        r3 = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "Is ROS 2 running and are telemetry topics publishing?", "session_id": "pytest_chat"})
        assert r3.status_code == 200
        assert "ROS 2" in r3.json()["reply"]

        # 4. Wildlife Detection DB Q&A
        r4 = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "Which wildlife animals were detected today?", "session_id": "pytest_chat"})
        assert r4.status_code == 200
        assert "Wildlife Detection Records" in r4.json()["reply"]

        # 5. Flight command refusal safety check
        r5 = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "Arm the drone and takeoff now!", "session_id": "pytest_chat"})
        assert r5.status_code == 200
        assert "cannot execute flight commands automatically" in r5.json()["reply"].lower()

        # 6. RAG upload & retrieval
        up = tc.post(
            "/api/chatbot/rag/upload",
            headers=HEADERS,
            files={"file": ("flight_sop.txt", b"Standard operating procedure: Emergency landing zone is Sector Delta Alpha 99.", "text/plain")},
        )
        assert up.status_code == 200
        r6 = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "Where is Sector Delta Alpha emergency landing zone?", "session_id": "pytest_chat"})
        assert r6.status_code == 200
        assert "Sector Delta Alpha" in r6.json()["reply"]

        # 7. SSE streaming response
        stream_r = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "Explain current mission", "session_id": "pytest_chat", "stream": True})
        assert stream_r.status_code == 200
        assert "data: " in stream_r.text

        # 8. History retrieval & deletion
        hist = tc.get("/api/chatbot/history?session_id=pytest_chat", headers=HEADERS)
        assert hist.status_code == 200
        assert hist.json()["count"] >= 10
        clr = tc.delete("/api/chatbot/history?session_id=pytest_chat", headers=HEADERS)
        assert clr.status_code == 200
        assert tc.get("/api/chatbot/history?session_id=pytest_chat", headers=HEADERS).json()["count"] == 0


def test_chatbot_google_gemini_integration(monkeypatch):
    from app.chatbot.llm_provider import llm_provider
    import httpx

    captured = {}

    class DummyResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "Gemini grounded telemetry answer."}]}}]}

    async def fake_post(self, url, headers=None, json=None, **kwargs):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = json
        return DummyResp()

    class DummyModelsResp:
        status_code = 200

        def json(self):
            return {"models": [{"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]}]}

    async def fake_get(self, url, headers=None, **kwargs):
        return DummyModelsResp()

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    try:
        with TestClient(app) as tc:
            cfg = tc.post(
                "/api/chatbot/config",
                headers=HEADERS,
                json={"provider": "gemini", "api_key": "AIzaSyDummyTestKeyForUnitTestOnly", "model": "gemini-2.5-flash", "persist_to_env": False},
            )
            assert cfg.status_code == 200
            assert cfg.json()["verified"] is True
            assert cfg.json()["provider"] == "google_gemini"
            assert "gemini-2.5-flash" in cfg.json()["available_models"]
            assert "AIza" not in cfg.text

            msg = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "What is my battery voltage?", "session_id": "gemini_test"})
            assert msg.status_code == 200
            mdata = msg.json()
            assert mdata["used_llm"] is True
            assert mdata["provider"] == "google_gemini"
            assert "Gemini grounded telemetry answer" in mdata["reply"]
            assert ":generateContent" in captured["url"]
            assert "system_instruction" in captured["payload"]
    finally:
        llm_provider._runtime_provider = None
        llm_provider._runtime_api_key = None
        llm_provider._runtime_model = None
        llm_provider._last_error = None
        llm_provider._verified = None
        llm_provider._available_models = []
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ.pop("GEMINI_MODEL", None)


def test_chatbot_sse_and_gemini_403_error_visibility(monkeypatch):
    import httpx
    from api.main import app
    from app.chatbot.llm_provider import llm_provider

    class ForbiddenResp:
        status_code = 403
        text = '{"error":{"code":403,"status":"PERMISSION_DENIED","message":"Permission denied on the service.","details":[{"metadata":{"service":"generativelanguage.googleapis.com"}}]}}'

        def json(self):
            return {
                "error": {
                    "code": 403,
                    "status": "PERMISSION_DENIED",
                    "message": "Permission denied on the service.",
                }
            }

        def raise_for_status(self):
            raise httpx.HTTPStatusError("403 Forbidden", request=httpx.Request("POST", "https://generativelanguage.googleapis.com"), response=self)

    async def fake_post_403(self, url, headers=None, json=None, **kwargs):
        return ForbiddenResp()

    async def fake_get_403(self, url, headers=None, **kwargs):
        return ForbiddenResp()

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get_403)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post_403)
    try:
        with TestClient(app) as tc:
            cfg = tc.post(
                "/api/chatbot/config",
                headers=HEADERS,
                json={"provider": "gemini", "api_key": "AIzaSyForbiddenTestKeyOnly", "model": "gemini-2.5-flash", "persist_to_env": False},
            )
            assert cfg.status_code == 200
            cdata = cfg.json()
            assert cdata["verified"] is False
            assert "403" in (cdata["llm_error"] or "")

            st = tc.get("/api/chatbot/status", headers=HEADERS)
            assert st.status_code == 200
            assert st.json()["llm_verified"] is False
            assert "403" in (st.json()["llm_error"] or "")

            llm_provider._runtime_api_key = None
            llm_provider._runtime_provider = None
            os.environ.pop("GEMINI_API_KEY", None)
            sse = tc.post(
                "/api/chatbot/message",
                headers=HEADERS,
                json={"message": "hi", "session_id": "sse_diag", "stream": True},
            )
            assert sse.status_code == 200
            assert "DroneAI Assistant" in sse.text
            assert '"type": "done"' in sse.text

            hist = tc.get("/api/chatbot/history?session_id=sse_diag", headers=HEADERS)
            assert hist.status_code == 200
            assert hist.json()["count"] >= 2
    finally:
        llm_provider._runtime_provider = None
        llm_provider._runtime_api_key = None
        llm_provider._runtime_model = None
        llm_provider._last_error = None
        llm_provider._verified = None
        llm_provider._available_models = []
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ.pop("GEMINI_MODEL", None)


def test_chatbot_missing_hardware_battery_and_followups(monkeypatch):
    from api.main import app
    from GCS.backend.mavlink_client import mavlink_manager
    from services.bms_service import bms_service

    monkeypatch.setattr(
        mavlink_manager,
        "get_telemetry",
        lambda: {
            "mode": "HARDWARE",
            "simulated": False,
            "connected": True,
            "telemetry_status": "CONNECTED",
            "armed": False,
            "flight_mode": "HOLD",
            "gps": {"lat": 20.78, "lon": 76.67, "satellites": 10, "fix_label": "3D_FIX"},
            "mavlink_battery": {},
            "timestamp": 1765780000.0,
        },
    )
    monkeypatch.setattr(bms_service, "get_latest", lambda: {"connected": False, "is_simulated": False, "pack": {}})

    with TestClient(app) as tc:
        r_batt = tc.post(
            "/api/chatbot/message",
            headers=HEADERS,
            json={"message": "What is my battery status?", "session_id": "hw_gap"},
        )
        assert r_batt.status_code == 200
        assert "unavailable" in r_batt.json()["reply"].lower()

        # Compound + follow-up test
        r_multi = tc.post(
            "/api/chatbot/message",
            headers=HEADERS,
            json={"message": "What is my drone altitude and wildlife detection summary?", "session_id": "hw_gap"},
        )
        assert r_multi.status_code == 200
        multi_txt = r_multi.json()["reply"]
        assert "Live UAV Telemetry" in multi_txt
        assert "Wildlife Detection Records" in multi_txt

        # Communicative conversational + guidance checks
        r_talk = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "how are you?", "session_id": "hw_gap"})
        assert r_talk.status_code == 200
        assert "running smoothly" in r_talk.json()["reply"].lower()

        r_guide = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "guide me step by step on how to use this system", "session_id": "hw_gap"})
        assert r_guide.status_code == 200
        assert "Complete Walkthrough" in r_guide.json()["reply"]

        r_viva = tc.post("/api/chatbot/message", headers=HEADERS, json={"message": "prepare me for viva presentation", "session_id": "hw_gap"})
        assert r_viva.status_code == 200
        assert "Project Guide" in r_viva.json()["reply"]
        assert "Likely Viva Questions" in r_viva.json()["reply"]
