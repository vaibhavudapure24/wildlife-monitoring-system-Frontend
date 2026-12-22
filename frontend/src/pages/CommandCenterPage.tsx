import { useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BatteryCharging,
  Clock,
  Cpu,
  Navigation,
  PawPrint,
  ShieldCheck,
  Sparkles,
  Thermometer,
  Video,
  Zap,
} from 'lucide-react';
import { MapContainer, TileLayer, Marker, Popup, CircleMarker, useMap } from 'react-leaflet';
import L from 'leaflet';

import { apiFetch } from '@/lib/api';
import { OverviewResponse } from '@/types/api';
import { useBMSTelemetry } from '@/hooks/useBMSTelemetry';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { SimulatedBadge, ErrorState } from '@/components/shared/StatusHelpers';
import { formatTimeAgo } from '@/lib/utils';
import { useAppStore } from '@/store/useAppStore';
import { WildlifeProtectionPanel } from '@/components/threats/WildlifeProtectionPanel';

// Fix default Leaflet marker icon paths in Vite bundles
const droneIcon = L.divIcon({
  className: 'custom-drone-marker',
  html: '<div style="width:18px;height:18px;border-radius:9999px;background:#10b981;border:3px solid #ecfdf5;box-shadow:0 0 12px #10b981;"></div>',
  iconSize: [18, 18],
  iconAnchor: [9, 9],
});

const HOME_LAT = 20.7804738;
const HOME_LON = 76.6780264;

function RecenterControl({ lat, lon }: { lat: number; lon: number }) {
  const map = useMap();
  useEffect(() => {
    map.setView([lat, lon], map.getZoom(), { animate: true });
  }, [lat, lon, map]);
  return null;
}

export function CommandCenterPage() {
  const apiUrl = useAppStore((s) => s.apiUrl);

  const overviewQuery = useQuery<OverviewResponse>({
    queryKey: ['overview', apiUrl],
    queryFn: () => apiFetch<OverviewResponse>('/overview'),
    refetchInterval: 5000,
    retry: 1,
  });

  const { snapshot: bms } = useBMSTelemetry();

  const data = overviewQuery.data;
  const activeBms = bms ?? data?.bms ?? null;
  const isSim = Boolean(activeBms?.is_simulated);
  const batteryPct = activeBms?.pack?.soc_pct ?? null;
  const flightMin = activeBms?.flight_estimate?.remaining_min ?? null;
  const droneLat = activeBms?.drone?.latitude ?? HOME_LAT;
  const droneLon = activeBms?.drone?.longitude ?? HOME_LON;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight">Command Center</h1>
          <p className="text-xs text-muted-foreground mt-0.5">
            Autonomous Wildlife Surveillance, Drone Telemetry &amp; 4S2P BMS Operations
          </p>
        </div>
        <div className="flex items-center gap-2">
          <SimulatedBadge isSimulated={isSim} label="SIMULATED TELEMETRY" />
          <Link
            to="/live"
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 transition"
          >
            <Video className="h-3.5 w-3.5" /> Open Live Monitoring
          </Link>
        </div>
      </div>

      {overviewQuery.isError && (
        <ErrorState
          message={(overviewQuery.error as Error).message}
          onRetry={() => overviewQuery.refetch()}
        />
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Animals Today</span>
              <PawPrint className="h-4 w-4 text-emerald-400" />
            </CardDescription>
          </CardHeader>
          <CardContent>
            {overviewQuery.isLoading ? (
              <Skeleton className="h-8 w-16" />
            ) : (
              <div className="font-display text-2xl font-bold text-emerald-400">
                {data?.kpis.animals_today ?? 0}
              </div>
            )}
            <div className="text-[11px] text-muted-foreground mt-1">
              Total logged: {data?.kpis.total_detections ?? 0}
            </div>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Species Count</span>
              <Sparkles className="h-4 w-4 text-emerald-400" />
            </CardDescription>
          </CardHeader>
          <CardContent>
            {overviewQuery.isLoading ? (
              <Skeleton className="h-8 w-16" />
            ) : (
              <div className="font-display text-2xl font-bold">
                {data?.kpis.species_count ?? 0}
              </div>
            )}
            <div className="text-[11px] text-muted-foreground mt-1">
              Registered: {data?.kpis.total_animals_registered ?? 0}
            </div>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Active Alerts</span>
              <AlertTriangle className="h-4 w-4 text-amber-400" />
            </CardDescription>
          </CardHeader>
          <CardContent>
            {overviewQuery.isLoading ? (
              <Skeleton className="h-8 w-16" />
            ) : (
              <div className="font-display text-2xl font-bold text-amber-400">
                {data?.kpis.active_alerts ?? 0}
              </div>
            )}
            <div className="text-[11px] text-red-400 mt-1">
              {data?.kpis.critical_alerts ?? 0} critical
            </div>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Drone Battery</span>
              <BatteryCharging className="h-4 w-4 text-emerald-400" />
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex items-center gap-2">
              <div
                className={`font-display text-2xl font-bold ${
                  batteryPct !== null && batteryPct <= 25
                    ? 'text-red-400'
                    : batteryPct !== null && batteryPct <= 45
                    ? 'text-amber-400'
                    : 'text-emerald-400'
                }`}
              >
                {batteryPct !== null ? `${batteryPct.toFixed(1)}%` : 'N/A'}
              </div>
            </div>
            <div className="mt-1.5 flex items-center gap-1.5">
              <SimulatedBadge isSimulated={isSim} />
              {!isSim && activeBms?.connected && (
                <span className="text-[11px] text-emerald-400">ESP32-S3 Live</span>
              )}
            </div>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Flight Time Left</span>
              <Clock className="h-4 w-4 text-sky-400" />
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="font-display text-2xl font-bold">
              {flightMin !== null ? `${flightMin}m` : 'N/A'}
            </div>
            <div className="mt-1.5 flex items-center gap-1.5">
              <SimulatedBadge isSimulated={isSim} />
              {activeBms?.flight_estimate?.rth_warning && (
                <Badge variant="destructive">RTH LOW</Badge>
              )}
            </div>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>System Health</span>
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="font-display text-2xl font-bold capitalize text-emerald-400">
              {data?.kpis.system_health ?? 'Checking'}
            </div>
            <div className="text-[11px] text-muted-foreground mt-1">
              Cameras: {data?.kpis.active_cameras ?? 0}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Main Grid: Drone & BMS Pulse + Sightings Map */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Drone & 4S2P BMS Quick Telemetry + Species Pulse */}
        <Card className="glass-card lg:col-span-5 flex flex-col justify-between">
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-emerald-400" />
                Drone &amp; 4S2P BMS Telemetry
              </CardTitle>
              <CardDescription>ESP32-S3 (BQ76930 + INA228) &amp; Species Summary</CardDescription>
            </div>
            <SimulatedBadge isSimulated={isSim} />
          </CardHeader>
          <CardContent className="space-y-4">
            {/* Pack Metrics Grid */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="rounded-lg border border-border/70 bg-background/40 p-2.5">
                <div className="text-[10px] font-mono-tech text-muted-foreground flex items-center gap-1">
                  <Zap className="h-3 w-3 text-emerald-400" /> PACK
                </div>
                <div className="font-display text-sm font-bold mt-0.5">
                  {activeBms?.pack ? `${activeBms.pack.voltage_v.toFixed(2)} V` : 'N/A'}
                </div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/40 p-2.5">
                <div className="text-[10px] font-mono-tech text-muted-foreground">CURRENT</div>
                <div className="font-display text-sm font-bold mt-0.5">
                  {activeBms?.pack ? `${activeBms.pack.current_a.toFixed(1)} A` : 'N/A'}
                </div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/40 p-2.5">
                <div className="text-[10px] font-mono-tech text-muted-foreground">POWER</div>
                <div className="font-display text-sm font-bold mt-0.5">
                  {activeBms?.pack ? `${activeBms.pack.power_w.toFixed(0)} W` : 'N/A'}
                </div>
              </div>
              <div className="rounded-lg border border-border/70 bg-background/40 p-2.5">
                <div className="text-[10px] font-mono-tech text-muted-foreground flex items-center gap-1">
                  <Thermometer className="h-3 w-3 text-amber-400" /> PEAK
                </div>
                <div className="font-display text-sm font-bold mt-0.5">
                  {activeBms?.temperatures_c
                    ? `${Math.max(...Object.values(activeBms.temperatures_c)).toFixed(1)} °C`
                    : 'N/A'}
                </div>
              </div>
            </div>

            {/* 4S Individual Cells */}
            {activeBms?.cells_v && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px] font-mono-tech text-muted-foreground">
                  <span>4S Cell Balance (Δ {((activeBms.cell_delta_v ?? 0) * 1000).toFixed(0)} mV)</span>
                  <span>SoH {activeBms.pack?.soh_pct ?? 98}%</span>
                </div>
                <div className="grid grid-cols-4 gap-2">
                  {activeBms.cells_v.map((v, i) => (
                    <div key={i} className="rounded-md border border-border/60 px-2 py-1.5 text-center">
                      <div className="text-[10px] font-mono-tech text-muted-foreground">C{i + 1}</div>
                      <div className="text-xs font-mono-tech font-bold text-emerald-400">{v.toFixed(3)}V</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Drone Flight State */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 px-3 py-2 text-xs">
              <div className="flex items-center gap-2">
                <Navigation className="h-3.5 w-3.5 text-sky-400" />
                <span className="font-mono-tech font-semibold">
                  {activeBms?.drone?.flight_mode ?? 'STANDBY'}
                </span>
                <span className="text-muted-foreground font-mono-tech">
                  Alt {activeBms?.drone?.relative_alt_m ?? 0}m · {activeBms?.drone?.ground_speed_mps ?? 0} m/s
                </span>
              </div>
              <Link to="/bms" className="text-emerald-400 hover:underline font-medium">
                Full BMS →
              </Link>
            </div>

            {/* Wildlife Species Breakdown */}
            <div className="space-y-1.5 pt-2 border-t border-border/60">
              <div className="flex items-center justify-between text-[11px] font-mono-tech text-muted-foreground">
                <span>DETECTED SPECIES BREAKDOWN</span>
                <Link to="/analytics" className="text-emerald-400 hover:underline">Analytics →</Link>
              </div>
              {Object.keys(data?.species_counts ?? {}).length === 0 ? (
                <div className="text-xs text-muted-foreground py-1">
                  No wildlife species recorded yet.
                </div>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {Object.entries(data?.species_counts ?? {}).map(([species, count]) => (
                    <Badge key={species}>
                      {species}: {count}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Sightings Map */}
        <Card className="glass-card lg:col-span-7">
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Sightings &amp; Drone Position Map</CardTitle>
              <CardDescription>Live drone GPS coordinates and logged detections</CardDescription>
            </div>
            <SimulatedBadge isSimulated={isSim} label="SIMULATED GPS" />
          </CardHeader>
          <CardContent>
            <div className="h-64 w-full rounded-xl overflow-hidden border border-border">
              <MapContainer center={[droneLat, droneLon]} zoom={16} className="h-full w-full">
                <TileLayer
                  attribution="Esri World Imagery"
                  url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
                />
                <RecenterControl lat={droneLat} lon={droneLon} />
                <Marker position={[droneLat, droneLon]} icon={droneIcon}>
                  <Popup>
                    Drone ({isSim ? 'Simulated' : 'Hardware'})<br />
                    Alt: {activeBms?.drone?.relative_alt_m ?? 70} m
                  </Popup>
                </Marker>
                {(data?.recent_detections ?? [])
                  .filter((d) => d.gps_lat != null && d.gps_lon != null)
                  .map((d) => (
                    <CircleMarker
                      key={d.id}
                      center={[d.gps_lat as number, d.gps_lon as number]}
                      radius={7}
                      pathOptions={{ color: '#10b981', fillColor: '#10b981', fillOpacity: 0.7 }}
                    >
                      <Popup>
                        {d.species} ({(d.confidence * 100).toFixed(1)}%)
                      </Popup>
                    </CircleMarker>
                  ))}
              </MapContainer>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Activity Timeline */}
      <Card className="glass-card">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-emerald-400" />
            Activity Timeline
          </CardTitle>
          <CardDescription>Latest database detections and alerts</CardDescription>
        </CardHeader>
        <CardContent>
          {(data?.recent_detections?.length ?? 0) === 0 && (data?.recent_alerts?.length ?? 0) === 0 ? (
            <div className="text-xs text-muted-foreground py-6 text-center">
              No detections or alerts logged in the database yet. Upload an image in Live Monitoring or Animal Records to log real sightings.
            </div>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {(data?.recent_alerts ?? []).map((a) => (
                <div key={`a-${a.id}`} className="flex items-center justify-between rounded-lg border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs">
                  <div className="flex items-center gap-2">
                    <Badge variant={a.severity === 'critical' ? 'destructive' : 'warning'}>{a.severity}</Badge>
                    <span>{a.message}</span>
                  </div>
                  <span className="text-muted-foreground font-mono-tech">{formatTimeAgo(a.timestamp)}</span>
                </div>
              ))}
              {(data?.recent_detections ?? []).slice(0, 10).map((d) => (
                <div key={`d-${d.id}`} className="flex items-center justify-between rounded-lg border border-border/60 px-3 py-2 text-xs">
                  <div className="flex items-center gap-2">
                    <Badge>{d.species}</Badge>
                    <span className="text-muted-foreground">
                      Confidence {(d.confidence * 100).toFixed(1)}% · Camera {d.camera_id || 'default'}
                    </span>
                  </div>
                  <span className="text-muted-foreground font-mono-tech">{formatTimeAgo(d.timestamp)}</span>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Wildlife Protection & Threat Monitoring */}
      <WildlifeProtectionPanel />
    </div>
  );
}
