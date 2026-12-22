# GCS Frontend Module

The React + TypeScript GCS UI module lives inside `frontend/src/gcs/` so Vite, Tailwind CSS, TypeScript (`tsc -b`), and Vercel (`Root Directory: frontend`) resolve `frontend/node_modules` natively without duplicate source files:

- `frontend/src/gcs/GCSPage.tsx` (QGroundControl-inspired 8-view shell)
- `frontend/src/gcs/components/` (`FlightHUD.tsx`, `ControlPanel.tsx`, `DroneLiveMap.tsx`, `GCSBatteryCard.tsx`)
- `frontend/src/gcs/views/` (`OverviewView`, `LiveFlightView`, `MissionPlannerView`, `CameraMonitoringView`, `WildlifeDetectionView`, `BatteryMonitoringView`, `FlightLogsView`, `GCSSettingsView`)
- `frontend/src/gcs/hooks/` (`useGCSTelemetry.ts`, `useAudioAlert.ts`)
