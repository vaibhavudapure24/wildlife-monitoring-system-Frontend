import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { ControlPanel } from '../components/ControlPanel';
import { DroneLiveMap } from '../components/DroneLiveMap';
import { FlightHUD } from '../components/FlightHUD';
import type { GCSStateSnapshot, GCSWildlifeResponse } from '../types';

export function LiveFlightView({
  state,
  wildlife,
  onRefresh,
}: {
  state: GCSStateSnapshot;
  wildlife?: GCSWildlifeResponse;
  onRefresh: () => void;
}) {
  const { telemetry, safety } = state;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7">
          <Card className="border-slate-700/70 bg-slate-950/90">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Interactive Flight Map &amp; Coordinate Inspector</CardTitle>
            </CardHeader>
            <CardContent>
              <DroneLiveMap
                telemetry={telemetry}
                wildlife={wildlife?.detections ?? []}
                waypoints={state.mission_summary?.waypoints ?? []}
                heightClass="h-[540px]"
                selectHint="Click anywhere on map to inspect GPS coordinates"
              />
            </CardContent>
          </Card>
        </div>

        <div className="lg:col-span-5 space-y-4">
          <FlightHUD telemetry={telemetry} />
          <ControlPanel telemetry={telemetry} safety={safety} onExecuted={onRefresh} />

          <Card className="border-slate-700/70 bg-slate-950/90">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Home &amp; Navigation Telemetry</CardTitle>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-2 text-xs font-mono-tech">
              <div className="p-2 rounded bg-slate-900 border border-slate-800">
                <div className="text-[10px] text-slate-400">HOME LOCATION</div>
                <div>{telemetry.home.lat.toFixed(6)}, {telemetry.home.lon.toFixed(6)}</div>
              </div>
              <div className="p-2 rounded bg-slate-900 border border-slate-800">
                <div className="text-[10px] text-slate-400">ATTITUDE (R / P / Y)</div>
                <div>
                  {telemetry.attitude.roll_deg.toFixed(1)}° / {telemetry.attitude.pitch_deg.toFixed(1)}° / {telemetry.attitude.yaw_deg.toFixed(1)}°
                </div>
              </div>
              <div className="p-2 rounded bg-slate-900 border border-slate-800">
                <div className="text-[10px] text-slate-400">AMSL ALTITUDE</div>
                <div>{(telemetry.altitude_m ?? 0).toFixed(1)} m</div>
              </div>
              <div className="p-2 rounded bg-slate-900 border border-slate-800">
                <div className="text-[10px] text-slate-400">HEARTBEAT AGE</div>
                <div>{telemetry.heartbeat_age_s !== null ? `${telemetry.heartbeat_age_s}s` : 'N/A'}</div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
