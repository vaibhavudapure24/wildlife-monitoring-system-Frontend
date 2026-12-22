# AI Wildlife Monitoring System — Drone & BMS Web Dashboard

React 18 + Vite + TypeScript + Tailwind CSS + Recharts + React-Leaflet dashboard for the **AI Wildlife Monitoring System with Long-Endurance Drone and Battery Management System (ESP32-S3 BQ76930 + INA228)**.

## Folder Structure

```text
frontend/
├── index.html
├── package.json
├── tsconfig.json
├── tailwind.config.js
├── postcss.config.js
├── vite.config.ts
├── vercel.json
├── .env.example
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── index.css
    ├── vite-env.d.ts
    ├── types/api.ts
    ├── store/useAppStore.ts
    ├── lib/
    │   ├── api.ts
    │   ├── navigation.ts
    │   └── utils.ts
    ├── hooks/useBMSTelemetry.ts
    ├── components/
    │   ├── layout/{AppShell.tsx, CommandPalette.tsx}
    │   ├── shared/StatusHelpers.tsx
    │   └── ui/{badge.tsx, button.tsx, card.tsx, skeleton.tsx, toaster.tsx}
    └── pages/
        ├── CommandCenterPage.tsx
        ├── LiveMonitoringPage.tsx
        ├── DroneBMSPage.tsx
        ├── MissionMapPage.tsx
        ├── AnimalRecordsPage.tsx
        ├── AnimalProfilePage.tsx
        ├── AnalyticsPage.tsx
        ├── AlertsCenterPage.tsx
        ├── MediaGalleryPage.tsx
        ├── ReportsPage.tsx
        ├── TrainingPage.tsx
        ├── SettingsPage.tsx
        └── SystemStatusPage.tsx
```

## Run Locally (Linux)

1. **Start FastAPI Backend** (from repo root):
   ```bash
   python3 -m uvicorn main:app --host 0.0.0.0 --port 8000
   ```
2. **Start React Frontend**:
   ```bash
   cd frontend
   cp .env.example .env
   npm install
   npm run dev
   ```
   Open `http://localhost:5173`.

## Run Locally (Windows PowerShell)

1. **Start FastAPI Backend** (from repo root):
   ```powershell
   python -m uvicorn main:app --host 0.0.0.0 --port 8000
   ```
2. **Start React Frontend**:
   ```powershell
   cd frontend
   copy .env.example .env
   npm install
   npm run dev
   ```
   Open `http://localhost:5173`.

## Deploy Frontend to Vercel (Backend on Separate GPU/VPS Host)

Because PyTorch/YOLO exceeds Vercel's 250 MB serverless limit, deploy the FastAPI backend on a GPU/VPS host (or Railway/Render/local tunnel) and deploy `frontend/` to Vercel:

1. Push `frontend/` to your GitHub repository (or set Root Directory to `frontend` in Vercel).
2. Set Vercel Environment Variable:
   - `VITE_API_URL` = `https://your-backend-host.example.com`
3. Build command: `npm run build` · Output directory: `dist` (SPA routing handled by `vercel.json`).
