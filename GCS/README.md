# AI-Powered Drone Ground Control Station (GCS)

Modular Ground Control Station for the **AI-Based Wildlife Monitoring System Using High-Endurance UAV**, built to integrate cleanly with the existing `backend/` (FastAPI + YOLOv11/ByteTrack + 4S2P BMS) and `frontend/` (React + TypeScript + Vite + Leaflet) without breaking any existing routes or features.

## Folder Structure

- `GCS/backend/`: MAVLink client (`pymavlink` over USB/Serial, UDP/SITL, TCP), UAV flight simulator, safety & authorization interlocks, mission planner/uploader, 4S2P BMS adapter (`14.4V` nominal / `16.8V` max / `10Ah` / `144Wh`), wildlife-only YOLO bridge, alerts engine, additive SQLAlchemy models (`gcs_missions`, `gcs_mission_waypoints`, `gcs_flight_logs`, `gcs_command_audit`), and FastAPI router (`/gcs/*`, `WS /ws/gcs`).
- `GCS/frontend/`: See [README.md](frontend/README.md) — UI source lives in `frontend/src/gcs/` and is mounted at `/gcs` in the dashboard sidebar.
- `GCS/tests/`: Automated pytest suite covering safety locks, mission validation, battery non-fabrication, wildlife-only filtering, and simulation/API endpoints.

## Running Locally

1. Start the backend from `backend/` (automatically mounts `GCS.backend.router` from repo root):
   ```bash
   cd backend
   ./Start_Backend.sh
   ```
2. Start the frontend from `frontend/`:
   ```bash
   cd frontend
   ./Start_Frontend.sh
   ```
3. Open `http://localhost:5173/gcs` (configure `API Key` in Settings if `API_SECRET_KEY` is enabled).

## Safety & Simulation Separation

- **SIMULATION Mode**: Default mode for safe development/testing. Every telemetry packet, battery reading, map marker, and command response is explicitly tagged `mode: "SIMULATION"` / `simulated: true`. Real MAVLink flight commands are **never** sent in simulation mode.
- **HARDWARE Mode (`pymavlink`)**: Supports USB/Serial (`/dev/ttyACM0`), UDP (`udp:0.0.0.0:14550` / ArduPilot SITL), and TCP (`tcp:127.0.0.1:5760`). Requires explicit admin authorization (`hardware_control_enabled = true`), active heartbeat, confirmation, and altitude/geofence checks before any flight command executes.
