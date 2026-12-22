import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { FlightHUD } from '../components/FlightHUD';
import { ControlPanel } from '../components/ControlPanel';
import { DroneLiveMap } from '../components/DroneLiveMap';
import { GCSBatteryCard } from '../components/GCSBatteryCard';
import type { GCSStateSnapshot, GCSWildlifeResponse } from '../types';

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function OverviewView({
  state,
  wildlife,
  onRefresh,
}: {
  state: GCSStateSnapshot;
  wildlife?: GCSWildlifeResponse;
  onRefresh: () => void;
}) {
  const { telemetry, battery, safety } = state;

  return (
    <div className="space-y-4">
      {/* Top 18-metric Telemetry KPI Grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3">
        <Card className="bg-slate-950/80 border-slate-800">
          <CardContent className="p-3">
            <div className="text-[10px] font-mono-tech text-slate-400">DRONE LINK</div>
            <div className="mt-1 flex items-center gap-1.5">
              <Badge variant={telemetry.connected ? 'default' : 'destructive'}>
                {telemetry.connected ? 'CONNECTED' : 'DISCONNECTED'}
              </Badge>
            </div>
            <div className="text-[10px] text-slate-500 mt-1 truncate">{telemetry.telemetry_status}</div>
          </CardContent>
        </Card>

        <Card className="bg-slate-950/80 border-slate-800">
          <CardContent className="p-3">
            <div className="text-[10px] font-mono-tech text-slate-400">ARM / FLIGHT MODE</div>
            <div className="mt-1 flex items-center gap-1.5">
              <Badge variant={telemetry.armed ? 'warning' : 'secondary'}>
                {telemetry.armed ? 'ARMED' : 'DISARMED'}
              </Badge>
              <span className="text-xs font-mono-tech font-bold text-sky-400">{telemetry.flight_mode}</span>
            </div>
            <div className="text-[10px] text-slate-500 mt-1">{telemetry.flight_status}</div>
          </CardContent>
        </Card>

        <Card className="bg-slate-950/80 border-slate-800">
          <CardContent className="p-3 font-mono-tech">
            <div className="text-[10px] text-slate-400">GPS &amp; SATELLITES</div>
            <div className="text-xs font-bold text-slate-100 mt-1">
              {telemetry.gps.lat !== null ? `${telemetry.gps.lat.toFixed(5)}, ${telemetry.gps.lon?.toFixed(5)}` : 'NO FIX'}
            </div>
            <div className="text-[10px] text-emerald-400 mt-0.5">
              {telemetry.gps.satellites} sats ({telemetry.gps.fix_label})
            </div>
          </CardContent>
        </Card>

        <Card className="bg-slate-950/80 border-slate-800">
          <CardContent className="p-3 font-mono-tech">
            <div className="text-[10px] text-slate-400">ALT / GND / VSI</div>
            <div className="text-xs font-bold text-slate-100 mt-1">
              {(telemetry.relative_alt_m ?? 0).toFixed(1)}m | {telemetry.ground_speed_mps.toFixed(1)} m/s
            </div>
            <div className="text-[10px] text-amber-400 mt-0.5">
              VSI {telemetry.vertical_speed_mps.toFixed(2)} m/s | HDG {telemetry.heading_deg.toFixed(0)}°
            </div>
          </CardContent>
        </Card>

        <Card className="bg-slate-950/80 border-slate-800">
          <CardContent className="p-3 font-mono-tech">
            <div className="text-[10px] text-slate-400">HOME &amp; DURATION</div>
            <div className="text-xs font-bold text-slate-100 mt-1">
              {telemetry.distance_from_home_m !== null ? `${telemetry.distance_from_home_m.toFixed(0)} m` : 'N/A'} from Home
            </div>
            <div className="text-[10px] text-slate-400 mt-0.5">
              Flight {formatDuration(telemetry.flight_duration_s)}
            </div>
          </CardContent>
        </Card>

        <Card className="bg-slate-950/80 border-slate-800">
          <CardContent className="p-3 font-mono-tech">
            <div className="text-[10px] text-slate-400">4S2P BATTERY</div>
            <div className="text-xs font-bold text-emerald-400 mt-1">
              {battery.voltage_v !== null ? `${battery.voltage_v.toFixed(2)}V` : 'N/A'} ({battery.percentage !== null ? `${battery.percentage.toFixed(0)}%` : 'N/A'})
            </div>
            <div className="text-[10px] text-sky-400 mt-0.5">
              {battery.current_a !== null ? `${battery.current_a.toFixed(1)}A` : 'N/A'} | Est {battery.estimated_remaining_flight_min ?? '--'} min
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Main Split: HUD + Control Panel & Live Tactical Map */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-6 space-y-4">
          <FlightHUD telemetry={telemetry} />
          <ControlPanel telemetry={telemetry} safety={safety} onExecuted={onRefresh} />
          <GCSBatteryCard battery={battery} />
        </div>

        <div className="xl:col-span-6 space-y-4">
          <Card className="border-slate-700/70 bg-slate-950/90">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm flex items-center justify-between">
                <span>Live UAV Tactical Map</span>
                <span className="text-[11px] font-mono-tech text-slate-400">
                  Wildlife Markers: {wildlife?.total_wildlife_detections ?? state.wildlife_recent_count}
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent>
              <DroneLiveMap
                telemetry={telemetry}
                wildlife={wildlife?.detections ?? []}
                waypoints={state.mission_summary?.waypoints ?? []}
                heightClass="h-[520px]"
              />
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
