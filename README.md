# AI Wildlife Monitoring System — Long-Endurance Drone & BMS Platform

Monorepo structured for independent cloud deployments inside one GitHub repository:

- **`backend/`** — FastAPI + PyTorch + Ultralytics YOLO + ByteTrack + PostgreSQL API (deployable via Docker on **Render**).
- **`frontend/`** — React 18 + Vite + TypeScript + Tailwind surveillance dashboard (deployable statically on **Vercel**).

---

## Repository Structure

```text
wildlife-monitoring-system/
├── backend/
│   ├── api/            # FastAPI app factory, routers, WebSockets, auth dependencies
│   ├── detection/      # YOLO11 / YOLOv8 detectors + preprocessing/postprocessing
│   ├── tracking/       # Persistent ByteTrack & DeepSORT multi-object trackers
│   ├── behavior/       # LSTM / Transformer + kinematic behavior classifiers
│   ├── anomaly/        # Isolation Forest, One-Class SVM, Autoencoder + rules
│   ├── services/       # Camera pipelines, BMS, alerts, async upload jobs, scheduler
│   ├── database/       # SQLAlchemy ORM models, CRUD & Alembic migrations
│   ├── schemas/        # Pydantic v2 DTOs
│   ├── health/         # Animal activity, stress & injury risk estimators
│   ├── integrations/   # ESP32-S3 BMS, MAVLink drone, GPS, RFID, thermal adapters
│   ├── notifications/  # SMTP email, Telegram Bot, Twilio SMS notifiers
│   ├── reports/        # ReportLab PDF & CSV automated census reports
│   ├── scripts/        # ESP32 serial bridge & live OpenCV camera preview
│   ├── utils/          # Config loader, logger, device, GPS, image, security helpers
│   ├── configs/        # YAML configuration files
│   ├── models/         # Pretrained & custom weights (track large .pt with Git LFS)
│   ├── tests/          # pytest + httpx test suite
│   ├── main.py         # Uvicorn ASGI entrypoint
│   ├── Dockerfile      # Production Python 3.12 container for Render
│   ├── render.yaml     # Render Blueprint definition
│   ├── alembic.ini
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── requirements-local.txt
│   ├── .env.example
│   ├── .gitignore
│   └── README.md
│
├── frontend/
│   ├── src/
│   ├── public/
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── tailwind.config.js
│   ├── postcss.config.js
│   ├── vercel.json     # Vercel Vite build + SPA fallback rewrites
│   ├── .env.example
│   ├── .gitignore
│   └── README.md
│
├── README.md
└── .gitignore
```

---

## Local Quickstart

### 1. Backend
```bash
cd backend
cp .env.example .env
# Set DATABASE_URL (or DATABASE__*), API_SECRET_KEY, JWT_SECRET_KEY in backend/.env
./Start_Backend.sh
```
Backend runs at `http://localhost:8000` (`http://localhost:8000/docs`).

### 2. Frontend
```bash
cd frontend
cp .env.example .env
# Set VITE_API_URL=http://localhost:8000 and VITE_API_KEY=<matching API_SECRET_KEY>
npm install
npm run dev
```
Frontend runs at `http://localhost:5173`.

---

## Cloud Deployment (One GitHub Repository)

### Deploy Backend on Render (`backend/`)
1. Push this repository to GitHub (if committing `.pt` weights, track with Git LFS: `git lfs track "*.pt"`).
2. Create a PostgreSQL instance in Render and copy its **Internal/External Database URL**.
3. Create a **Web Service** in Render (or import `backend/render.yaml`):
   - **Root Directory**: `backend`
   - **Runtime**: `Docker`
   - **Health Check Path**: `/health`
   - **Environment Variables**:
     - `ENVIRONMENT=production`
     - `DATABASE_URL=<render-postgres-url>`
     - `API_SECRET_KEY=<strong-random-key>`
     - `JWT_SECRET_KEY=<strong-random-secret>`
     - `ADMIN_DEFAULT_PASSWORD=<initial-admin-password>`
     - `CORS_ORIGINS=https://<your-vercel-project>.vercel.app`
     - `DETECTION__DEVICE=cpu`
     - `DETECTION__MODEL_PATH=models/yolo11n.pt`
     - `DISABLE_CAMERA_AUTOSTART=true`

### Deploy Frontend on Vercel (`frontend/`)
1. In Vercel → **Add New Project** → select the same GitHub repository.
2. Set **Root Directory** to `frontend` (Framework: `Vite`, Build Command: `npm run build`, Output Directory: `dist`).
3. Set Environment Variables in Vercel:
   - `VITE_API_URL=https://<your-render-backend>.onrender.com`
   - `VITE_API_KEY=<exact same API_SECRET_KEY configured on Render>`
4. Deploy. Update `CORS_ORIGINS` on Render to include the final `.vercel.app` URL.

### Hosting Limitations on Render
- Render containers do **not** have physical USB cameras (`/dev/video0`), local ESP32 UART ports (`/dev/ttyACM0`), or NVIDIA GPUs on standard web plans. Use HTTP uploads (`/detect`, `/upload`), remote RTSP streams, and HTTP/MQTT BMS telemetry (`POST /battery/telemetry`), and configure `DETECTION__DEVICE=cpu` + `models/yolo11n.pt`.
