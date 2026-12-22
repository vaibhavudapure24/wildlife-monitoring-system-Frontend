"""
Communicative Knowledge, Conversational & Step-by-Step Guidance Engine for DroneAI Assistant.

Ensures DroneAI can hold natural conversations, answer general & engineering questions,
guide operators step-by-step through every module of the project, inspect uploaded RAG files,
and optionally retrieve cited Wikipedia summaries when external LLM keys are unavailable.
Never fabricates live sensor, telemetry, or detection records.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

import httpx


GUIDES: List[Dict[str, Any]] = [
    {
        "keywords": ("fix gemini", "gemini key", "403", "permission_denied", "google api", "aistudio", "llm error", "connect gemini"),
        "title": "How to Connect a Working Google Gemini API Key",
        "body": (
            "### Step-by-Step Guide: Connect Google Gemini\n"
            "Your current key returned `403 PERMISSION_DENIED` (`generativelanguage.googleapis.com` is disabled or restricted on that Google Cloud project).\n\n"
            "**Option A — Quickest (Google AI Studio):**\n"
            "1. Open Google AI Studio (`aistudio.google.com/apikey`) and click **Create API key**.\n"
            "2. Click the **Key icon** in the top-right bar of this DroneAI chat window.\n"
            "3. Paste the new key (`AIza...`), select `gemini-2.5-flash`, and click **Connect**.\n\n"
            "**Option B — Google Cloud Console:**\n"
            "1. Open Google Cloud Console → **APIs & Services** → **Library**.\n"
            "2. Enable **Generative Language API** (`generativelanguage.googleapis.com`).\n"
            "3. Ensure your key's API restrictions allow **Generative Language API**, then click the **Refresh** button above."
        ),
    },
    {
        "keywords": ("viva", "presentation", "defense", "project report", "abstract", "explain project", "explain this project", "whole project", "overview of project"),
        "title": "Project Overview & Viva Preparation Guide",
        "body": (
            "### Project Guide: AI-Based Wildlife Monitoring System with High-Endurance UAV & BMS\n"
            "1. **AI Detection & Tracking:** Uses **YOLOv11/YOLOv8** (`detection/detector.py`) with **ByteTrack** persistent tracking (`tracking/bytetrack_tracker.py`) so animals keep unique IDs instead of noisy position buckets.\n"
            "2. **Behavior & Anomaly Intelligence:** Speed/motion rules + **LSTM/Transformer** sequence model (`behavior/`) classify walking/running/resting, while **Isolation Forest** (`anomaly/`) flags unusual behavior.\n"
            "3. **4S2P Long-Endurance BMS:** **8× 21700 5000 mAh Li-ion cells** (`14.4V–14.8V` nominal, `16.8V` full, `10Ah / ~144–148Wh`) monitored via **ESP32-S3 + BQ76930 + INA228** with coulomb-counting SoC + flight endurance estimation.\n"
            "4. **Ground Control Station & ROS 2 Jazzy:** **PX4 / MAVLink** + **ROS 2 Jazzy** (`GCS/ros2_ws`: 11 packages, TF2, RViz2, Gazebo) + Leaflet live map, mission planner, and **DroneAI Assistant** with RAG.\n\n"
            "**Likely Viva Questions to Prepare:**\n"
            "- *Why 4S2P 21700 instead of LiPo?* Higher specific energy (~250 Wh/kg) for longer endurance missions.\n"
            "- *How does ByteTrack fix pseudo-IDs?* Kalman filter + IoU Hungarian association keeps persistent track IDs across frames.\n"
            "- *Why safety gates on GCS?* Prevents arm/takeoff commands without live heartbeat, geofence check, and operator confirmation."
        ),
    },
    {
        "keywords": ("camera", "webcam", "rtsp", "live feed", "video upload", "detect image", "yolo detection"),
        "title": "How to Use Live Camera & AI Wildlife Detection",
        "body": (
            "### Step-by-Step Guide: Live Camera & Detection\n"
            "1. Go to **Live Monitoring** in the left sidebar to view `/live?camera_id=usb_0` (laptop webcam or RTSP camera).\n"
            "2. Go to **Upload & Detect** to test still images (`POST /detect`) or video files (`POST /upload` async job + `/jobs/{id}`).\n"
            "3. Check **Evidence / All Records** and **Analytics** to view bounding-box snapshots, confidence scores, and species history.\n"
            "4. Adjust confidence threshold cleanly if you see false positives."
        ),
    },
    {
        "keywords": ("gcs", "mission", "waypoint", "flight", "takeoff", "arm", "gazebo", "sitl", "px4"),
        "title": "How to Use Drone GCS, Mission Planner & Simulation",
        "body": (
            "### Step-by-Step Guide: Drone GCS & Missions\n"
            "1. Open **Drone GCS** in the left sidebar.\n"
            "2. Check the mode indicator (`SIMULATION` vs `HARDWARE`) before doing anything.\n"
            "3. In **Mission Planner**, click points on the Leaflet map to create waypoints, set patrol altitude (`45–60 m` AGL) and speed (`6–8 m/s`), and validate before upload.\n"
            "4. For full **ROS 2 Jazzy + Gazebo**, start `GCS/ros2_ws/docker-compose.ros2.yml`, then click **Connect rosbridge (9090)** in **ROS 2 Diagnostics**."
        ),
    },
    {
        "keywords": ("deploy", "vercel", "render", "host", "github", "production"),
        "title": "Deployment Guide (Render Backend + Vercel Frontend)",
        "body": (
            "### Step-by-Step Guide: Hosting on Render & Vercel\n"
            "1. **Backend on Render:** Deploy `backend/` using Docker ([backend/Dockerfile](file:///home/vaibhav/Desktop/wildlife-monitoring-system-phase1/backend/Dockerfile) / `render.yaml`), set `API_SECRET_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, and `DISABLE_CAMERA_AUTOSTART=true`.\n"
            "2. **Frontend on Vercel:** Set Vercel **Root Directory** to `frontend`, Framework `Vite`, Build Command `npm run build`, Output `dist`, and configure env vars `VITE_API_URL` and `VITE_API_KEY`.\n"
            "3. Keep `backend/.env` out of Git (never commit API keys)."
        ),
    },
    {
        "keywords": ("guide me", "how to use", "how do i start", "getting started", "tutorial", "walkthrough", "what should i do", "help me"),
        "title": "Complete DroneAI & System Walkthrough",
        "body": (
            "### Complete Walkthrough — How to Use This System\n"
            "1. **Live Telemetry & Map:** Open **Drone GCS** to watch live UAV attitude, altitude, GPS track, and home distance.\n"
            "2. **Wildlife AI Detection:** Open **Live Monitoring** or **Upload & Detect** to run YOLOv11 + ByteTrack detection on webcam feeds, videos, or images.\n"
            "3. **4S2P Battery Safety:** Monitor pack voltage (`14.4V–16.8V`), cell spread (`< 0.30V`), temperature (`< 55°C`), and remaining flight time in **BMS / Drone GCS**.\n"
            "4. **Ask DroneAI Anything:** You can ask me about live telemetry, battery health, wildlife sightings, ROS 2 status, project architecture, viva prep, uploaded PDFs, or general UAV/AI topics!\n\n"
            "**What would you like me to guide you through first?** (e.g., *Fix Gemini API key*, *Viva Q&A*, *GCS Mission Planning*, *Live Camera Setup*, or *Deployment*)"
        ),
    },
]


TECH_TOPICS: List[Dict[str, Any]] = [
    {
        "keywords": ("yolo", "object detection", "yolov8", "yolo11", "bounding box"),
        "body": (
            "### YOLO11 / YOLOv8 Wildlife Detection\n"
            "- **Architecture:** Single-stage anchor-free object detector (`detection/detector.py`) wrapped in a thread-safe inference lock.\n"
            "- **Weights:** `models/yolo11n.pt` (fast CPU/edge inference) and `models/yolo11m.pt` (higher accuracy).\n"
            "- **Custom Wildlife vs COCO:** Pretrained COCO weights detect common classes (elephant, zebra, bear, giraffe, bird, etc.); custom forest datasets can be fine-tuned via `POST /training/start` (`training/train_yolo.py`)."
        ),
    },
    {
        "keywords": ("bytetrack", "tracking", "track id", "kalman"),
        "body": (
            "### ByteTrack Persistent Multi-Object Tracking\n"
            "- Replaces stateless position buckets with `supervision` **ByteTrack** (`tracking/bytetrack_tracker.py`).\n"
            "- Associates both high- and low-confidence boxes across frames via Kalman prediction + IoU matching so each animal keeps a persistent `track_id`, movement trail, and calibrated speed (`m/s`)."
        ),
    },
    {
        "keywords": ("isolation forest", "anomaly", "lstm", "behavior"),
        "body": (
            "### Behavior Recognition & Anomaly Detection\n"
            "- **Behavior (`behavior/`):** Classifies `walking`, `running`, `resting`, or `no-movement` using calibrated speed rules plus an optional LSTM/Transformer sequence interface.\n"
            "- **Anomaly (`anomaly/`):** Runs **Isolation Forest** over track features (speed spikes, abrupt stops, erratic variance) to trigger alerts like injury/limping suspicion or continuous panic running."
        ),
    },
    {
        "keywords": ("coulomb", "bq76930", "ina228", "esp32", "ovp", "uvp", "otp", "endurance", "4s2p"),
        "body": (
            "### 4S2P Smart BMS & Flight Endurance Engineering\n"
            "- **Pack:** `4S2P` Lithium-Ion (`8× 21700 5000 mAh`, `14.4V–14.8V` nominal, `16.8V` max, `10Ah`, `~144–148Wh`).\n"
            "- **Hardware:** **ESP32-S3** reads cell voltages & protection flags from **BQ76930** and bidirectional current/power from **INA228**, streaming telemetry over HTTP (`POST /battery/telemetry`), MQTT, or serial bridge.\n"
            "- **Protections:** OVP `4.3V/cell`, UVP `2.4V/cell`, OTP `55°C`, Imbalance `>= 0.30V`.\n"
            "- **SoC & Endurance:** Hybrid coulomb counting (`∫I dt`) with open-circuit voltage fallback; flight time divides usable energy (minus RTH reserve) by real-time/cruise power adjusted for payload & wind."
        ),
    },
    {
        "keywords": ("mavlink", "uxrce", "dds", "mavros", "rosbridge", "rviz", "tf2"),
        "body": (
            "### ROS 2 Jazzy, PX4, MAVLink & rosbridge Architecture\n"
            "- **MAVLink (`GCS/backend/mavlink_client.py`):** Handles heartbeat, GPS, attitude, battery, and mission upload over Serial/UDP/TCP.\n"
            "- **ROS 2 (`GCS/ros2_ws`):** 11 modular packages (`drone_telemetry`, `drone_control`, `drone_navigation`, `drone_mission_planner`, `drone_camera`, `wildlife_detection`, `battery_monitor`, `drone_mapping`, `drone_diagnostics`, `drone_simulation`, `wildlife_gcs_bringup`).\n"
            "- **Bridge:** `rosbridge_suite` exposes DDS topics (`/drone/telemetry`, `/battery/status`, `/wildlife/detections`) to FastAPI & React over `ws://127.0.0.1:9090`."
        ),
    },
    {
        "keywords": ("fastapi", "uvicorn", "sse", "websocket", "sqlalchemy", "alembic", "react", "vite"),
        "body": (
            "### Full-Stack Architecture (FastAPI + React/Vite)\n"
            "- **Backend (`backend/api/main.py`):** Modular routers, Pydantic v2 schemas, background camera worker threads, SQLAlchemy ORM (PostgreSQL with automatic SQLite fallback), JWT + `X-API-Key` auth, and SSE streaming for DroneAI.\n"
            "- **Frontend (`frontend/src/`):** React + TypeScript + Vite + Tailwind + Zustand state store + Leaflet interactive maps + `DroneAI Assistant` floating chat module."
        ),
    },
]


def match_small_talk(question: str) -> Optional[str]:
    q = re.sub(r"[^a-z0-9\s]", "", question.lower()).strip()
    if not q:
        return None
    if q in {"how are you", "how r u", "hows it going", "how are you doing"}:
        return (
            "I'm running smoothly and ready to help! You can ask me for **live UAV telemetry**, **4S2P battery diagnostics**, "
            "**wildlife detections**, **ROS 2 / PX4 status**, **step-by-step guides**, or **any technical question**."
        )
    if any(p in q for p in ("thank you", "thanks", "thx", "ty")):
        return "You're welcome! Let me know if you want to check live telemetry, test detections, or need guidance on the next step."
    if q in {"ok", "okay", "cool", "great", "nice", "awesome", "got it", "fine"}:
        return "Got it! What would you like to check or learn next? (Say **\"guide me\"** anytime for a walkthrough.)"
    if q in {"bye", "goodbye", "see you", "exit"}:
        return "Safe flights! Always verify pre-flight GPS lock, battery SoC, and geofence limits before arming."
    return None


def match_guide_or_topic(question: str) -> Optional[str]:
    q = question.lower()
    for g in GUIDES:
        if any(k in q for k in g["keywords"]):
            return g["body"]
    for t in TECH_TOPICS:
        if any(k in q for k in t["keywords"]):
            return t["body"]
    return None


async def fetch_wikipedia_summary(question: str) -> Optional[Dict[str, str]]:
    """
    Lightweight, read-only open-knowledge lookup via Wikipedia REST API for general questions
    when external LLM APIs (Gemini/OpenAI) are unavailable. Skipped during unit tests.
    """
    if os.getenv("PYTEST_CURRENT_TEST"):
        return None

    cleaned = re.sub(
        r"^(what is|what are|who is|who was|explain|define|tell me about|how does|how do|describe)\s+(an?|the)?\s*",
        "",
        question.strip(),
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[?!.]+$", "", cleaned).strip()
    if len(cleaned) < 2 or len(cleaned) > 100:
        return None

    headers = {"User-Agent": "DroneAI-WildlifeMonitoring/2.0 (Educational Project Assistant)"}
    try:
        async with httpx.AsyncClient(timeout=3.5, headers=headers) as client:
            search_r = await client.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "opensearch", "search": cleaned, "limit": 1, "namespace": 0, "format": "json"},
            )
            if search_r.status_code != 200:
                return None
            arr = search_r.json()
            if not isinstance(arr, list) or len(arr) < 2 or not arr[1]:
                return None
            title = str(arr[1][0])
            sum_r = await client.get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}")
            if sum_r.status_code != 200:
                return None
            data = sum_r.json()
            extract = (data.get("extract") or "").strip()
            if not extract:
                return None
            page_url = (data.get("content_urls", {}).get("desktop", {}).get("page")) or ""
            return {"title": data.get("title", title), "extract": extract, "url": page_url}
    except Exception:
        return None
