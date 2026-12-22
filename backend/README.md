# AI Wildlife Monitoring & Drone BMS — FastAPI Backend

Standalone FastAPI + PyTorch + Ultralytics YOLO + ByteTrack + PostgreSQL backend designed for container deployment on **Render** (and local GPU/USB webcam execution).

## Local Development

```bash
cd backend
cp .env.example .env
# Edit backend/.env with your local DATABASE_URL, API_SECRET_KEY, JWT_SECRET_KEY
./Start_Backend.sh
```

- Health: `http://localhost:8000/health`
- Swagger UI: `http://localhost:8000/docs`

## Render Deployment (`backend/` Root Directory)

1. Connect your GitHub repository on Render and create a **Web Service** (or use **Blueprint** pointing to `backend/render.yaml`).
2. Set **Root Directory** to `backend` and **Runtime** to `Docker`.
3. Attach a **Render PostgreSQL** database and set required Environment Variables:
   - `DATABASE_URL` (from Render PostgreSQL)
   - `API_SECRET_KEY` (must match `VITE_API_KEY` on Vercel)
   - `JWT_SECRET_KEY`
   - `ADMIN_DEFAULT_PASSWORD`
   - `CORS_ORIGINS=https://your-vercel-app.vercel.app`
   - `DETECTION__DEVICE=cpu`
   - `DETECTION__MODEL_PATH=models/yolo11n.pt`
   - `DISABLE_CAMERA_AUTOSTART=true`

## Important Render Hosting Limitations

- **No USB Webcam / Local Hardware**: Cloud containers do not have `/dev/video0`, `/dev/ttyACM0` ESP32 serial ports, or local RTSP LAN access. Use HTTP upload (`/detect`, `/upload`), remote public/tunneled RTSP streams, or HTTP telemetry (`POST /battery/telemetry`, MQTT).
- **CPU Inference**: Standard Render web instances have no NVIDIA GPU (`DETECTION__DEVICE=cpu`); use `models/yolo11n.pt` on Render rather than `yolo11m.pt` to stay within CPU & RAM budgets.
- **Ephemeral Filesystem**: Uploaded frames/reports under `outputs/` are ephemeral across container restarts unless backed by a Render Persistent Disk or object storage.
