import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  AlertTriangle,
  BatteryCharging,
  Box,
  ClipboardList,
  Compass,
  Globe,
  LayoutDashboard,
  MapPin,
  PawPrint,
  Settings,
  Video,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';
import { gcsApi } from './api';
import { useGCSTelemetry } from './hooks/useGCSTelemetry';
import { OverviewView } from './views/OverviewView';
import { LiveFlightView } from './views/LiveFlightView';
import { MissionPlannerView } from './views/MissionPlannerView';
import { CameraMonitoringView } from './views/CameraMonitoringView';
import { WildlifeDetectionView } from './views/WildlifeDetectionView';
import { BatteryMonitoringView } from './views/BatteryMonitoringView';
import { FlightLogsView } from './views/FlightLogsView';
import { GCSSettingsView } from './views/GCSSettingsView';
import { RVizView } from './views/RVizView';
import { ROS2DiagnosticsView } from './views/ROS2DiagnosticsView';
import { DroneLiveMap } from './components/DroneLiveMap';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import type { GCSWildlifeResponse, ROS2DiagnosticsResponse } from './types';

type GCSTab =
  | 'overview'
  | 'flight'
  | 'map'
  | 'rviz'
  | 'camera'
  | 'wildlife'
  | 'battery'
  | 'mission'
  | 'diagnostics'
  | 'logs'
  | 'settings';

const GCS_TABS: Array<{ id: GCSTab; label: string; icon: typeof LayoutDashboard }> = [
  { id: 'overview', label: 'System Overview', icon: LayoutDashboard },
  { id: 'flight', label: 'Live Flight', icon: Compass },
  { id: 'map', label: 'GPS Map', icon: Globe },
  { id: 'rviz', label: 'RViz2 View', icon: Box },
  { id: 'camera', label: 'Live Camera', icon: Video },
  { id: 'wildlife', label: 'Wildlife Detection', icon: PawPrint },
  { id: 'battery', label: 'Battery Monitoring', icon: BatteryCharging },
  { id: 'mission', label: 'Mission Planner', icon: MapPin },
  { id: 'diagnostics', label: 'ROS 2 Diagnostics', icon: Activity },
  { id: 'logs', label: 'Flight Logs', icon: ClipboardList },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export function GCSPage() {
  const apiUrl = useAppStore((s) => s.apiUrl);
  const [tab, setTab] = useState<GCSTab>('overview');
  const { state, wsConnected, isLoading, error, refetch } = useGCSTelemetry();

  const wildlifeQuery = useQuery<GCSWildlifeResponse>({
    queryKey: ['gcs-wildlife', apiUrl],
    queryFn: () => gcsApi.getWildlife(100),
    refetchInterval: 6000,
    retry: 1,
  });

  const diagQuery = useQuery<ROS2DiagnosticsResponse>({
    queryKey: ['gcs-ros2-diag', apiUrl],
    queryFn: gcsApi.getROS2Diagnostics,
    refetchInterval: 4000,
    retry: 1,
  });

  if (isLoading && !state) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-14 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (error && !state) {
    return <ErrorState message={(error as Error).message} onRetry={() => void refetch()} />;
  }

  if (!state) return null;

  const criticalAlerts = state.alerts.filter((a) => a.severity === 'critical' || a.severity === 'warning');

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-700/80 bg-slate-950/95 px-4 py-3 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-display text-lg font-bold tracking-tight">ROS 2 UAV Ground Control Station (GCS)</h1>
              {state.telemetry.simulated ? (
                <Badge variant="simulated">SIMULATION MODE</Badge>
              ) : (
                <Badge variant="default">REAL HARDWARE MODE</Badge>
              )}
              <Badge variant={state.telemetry.connected ? 'default' : 'destructive'}>
                {state.telemetry.connected ? 'TELEMETRY ONLINE' : 'DISCONNECTED'}
              </Badge>
              <Badge variant="outline">{wsConnected ? 'WS LIVE' : 'HTTP POLL'}</Badge>
              <Badge variant={diagQuery.data?.rosbridge_connected ? 'default' : 'outline'}>
                {diagQuery.data?.rosbridge_connected ? 'ROS2 DDS LIVE' : 'ROS2 BRIDGE STANDBY'}
              </Badge>
            </div>
            <p className="text-[11px] text-slate-400 font-mono-tech mt-0.5">
              {state.telemetry.uri} | Mode: {state.telemetry.flight_mode} | {state.telemetry.armed ? 'ARMED' : 'DISARMED'} | 4S2P: {state.battery.percentage ?? '--'}% ({state.battery.voltage_v ?? '--'}V)
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-1">
          {GCS_TABS.map((t) => {
            const Icon = t.icon;
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition ${
                  active
                    ? 'bg-emerald-500/20 border border-emerald-500/40 text-emerald-300'
                    : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 border border-transparent'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>
      </div>

      {criticalAlerts.length > 0 && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-2.5 flex flex-wrap items-center gap-3 text-xs">
          <AlertTriangle className="h-4 w-4 text-red-400 shrink-0" />
          <div className="flex flex-wrap gap-3">
            {criticalAlerts.map((a, i) => (
              <span key={`${a.code}-${i}`} className="text-red-200">
                <strong>{a.title}:</strong> {a.message}
              </span>
            ))}
          </div>
        </div>
      )}

      {tab === 'overview' && (
        <OverviewView
          state={state}
          wildlife={wildlifeQuery.data}
          onRefresh={() => {
            void refetch();
            void wildlifeQuery.refetch();
          }}
        />
      )}
      {tab === 'flight' && <LiveFlightView state={state} wildlife={wildlifeQuery.data} onRefresh={() => void refetch()} />}
      {tab === 'map' && (
        <Card className="border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Geographic GPS Map &amp; Local ENU Coordinates</CardTitle>
            <CardDescription>
              WGS84: {state.telemetry.gps.lat?.toFixed(6) ?? 'N/A'}, {state.telemetry.gps.lon?.toFixed(6) ?? 'N/A'} | Local ENU: E {diagQuery.data?.enu_frame.east_m ?? 0}m, N {diagQuery.data?.enu_frame.north_m ?? 0}m, Alt {(state.telemetry.relative_alt_m ?? 0).toFixed(1)}m
            </CardDescription>
          </CardHeader>
          <CardContent>
            <DroneLiveMap
              telemetry={state.telemetry}
              wildlife={wildlifeQuery.data?.detections ?? []}
              waypoints={state.mission_summary?.waypoints ?? []}
              heightClass="h-[580px]"
              selectHint="Click anywhere on map for coordinates"
            />
          </CardContent>
        </Card>
      )}
      {tab === 'rviz' && <RVizView state={state} diagnostics={diagQuery.data} wildlife={wildlifeQuery.data} />}
      {tab === 'camera' && <CameraMonitoringView state={state} />}
      {tab === 'wildlife' && (
        <WildlifeDetectionView
          state={state}
          wildlife={wildlifeQuery.data}
          onRefresh={() => {
            void wildlifeQuery.refetch();
            void refetch();
          }}
        />
      )}
      {tab === 'battery' && <BatteryMonitoringView state={state} />}
      {tab === 'mission' && <MissionPlannerView state={state} onRefresh={() => void refetch()} />}
      {tab === 'diagnostics' && <ROS2DiagnosticsView diagnostics={diagQuery.data} onRefresh={() => void diagQuery.refetch()} />}
      {tab === 'logs' && <FlightLogsView />}
      {tab === 'settings' && <GCSSettingsView state={state} onRefresh={() => void refetch()} />}
    </div>
  );
}
