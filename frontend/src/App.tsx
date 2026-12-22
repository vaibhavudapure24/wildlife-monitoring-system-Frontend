import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AppShell } from '@/components/layout/AppShell';
import { CommandCenterPage } from '@/pages/CommandCenterPage';
import { LiveMonitoringPage } from '@/pages/LiveMonitoringPage';
import { DroneBMSPage } from '@/pages/DroneBMSPage';
import { MissionMapPage } from '@/pages/MissionMapPage';
import { AnimalRecordsPage } from '@/pages/AnimalRecordsPage';
import { AnimalProfilePage } from '@/pages/AnimalProfilePage';
import { AllRecordsPage } from '@/pages/AllRecordsPage';
import { EvidencePage } from '@/pages/EvidencePage';
import { AnalyticsPage } from '@/pages/AnalyticsPage';
import { AlertsCenterPage } from '@/pages/AlertsCenterPage';
import { MediaGalleryPage } from '@/pages/MediaGalleryPage';
import { ImageLabPage } from '@/pages/ImageLabPage';
import { ReportsPage } from '@/pages/ReportsPage';
import { TrainingPage } from '@/pages/TrainingPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { SystemStatusPage } from '@/pages/SystemStatusPage';
import { GCSPage } from '@gcs/GCSPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 2000,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppShell>
          <Routes>
            <Route path="/" element={<CommandCenterPage />} />
            <Route path="/gcs/*" element={<GCSPage />} />
            <Route path="/live" element={<LiveMonitoringPage />} />
            <Route path="/bms" element={<DroneBMSPage />} />
            <Route path="/map" element={<MissionMapPage />} />
            <Route path="/animals" element={<AnimalRecordsPage />} />
            <Route path="/animals/:id" element={<AnimalProfilePage />} />
            <Route path="/records" element={<AllRecordsPage />} />
            <Route path="/evidence" element={<EvidencePage />} />
            <Route path="/analytics" element={<AnalyticsPage />} />
            <Route path="/alerts" element={<AlertsCenterPage />} />
            <Route path="/media" element={<MediaGalleryPage />} />
            <Route path="/image-lab" element={<ImageLabPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/training" element={<TrainingPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/status" element={<SystemStatusPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AppShell>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
