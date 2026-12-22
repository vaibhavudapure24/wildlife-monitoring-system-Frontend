import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, Play, Pause, Plus, Trash2, Upload } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useAppStore } from '@/store/useAppStore';
import { gcsApi } from '../api';
import { DroneLiveMap } from '../components/DroneLiveMap';
import type { GCSMission, GCSStateSnapshot, GCSWaypoint } from '../types';

export function MissionPlannerView({
  state,
  onRefresh,
}: {
  state: GCSStateSnapshot;
  onRefresh: () => void;
}) {
  const { apiUrl, pushToast } = useAppStore();
  const [missionName, setMissionName] = useState('Wildlife Corridor Patrol');
  const [defaultAlt, setDefaultAlt] = useState(50);
  const [defaultSpeed, setDefaultSpeed] = useState(8);
  const [rtlOnComplete, setRtlOnComplete] = useState(true);
  const [waypoints, setWaypoints] = useState<GCSWaypoint[]>([
    { seq: 0, lat: state.telemetry.home.lat + 0.001, lon: state.telemetry.home.lon + 0.0005, alt_m: 50, speed_mps: 8, action: 'WAYPOINT', hold_seconds: 0 },
    { seq: 1, lat: state.telemetry.home.lat + 0.0014, lon: state.telemetry.home.lon + 0.0015, alt_m: 55, speed_mps: 8, action: 'LOITER', hold_seconds: 10 },
  ]);

  const missionsQuery = useQuery<{ count: number; missions: GCSMission[] }>({
    queryKey: ['gcs-missions', apiUrl],
    queryFn: gcsApi.listMissions,
    retry: 1,
  });

  function addWaypoint(lat: number, lon: number) {
    setWaypoints((prev) => [
      ...prev,
      {
        seq: prev.length,
        lat,
        lon,
        alt_m: defaultAlt,
        speed_mps: defaultSpeed,
        action: 'WAYPOINT',
        hold_seconds: 0,
      },
    ]);
  }

  function moveWaypoint(idx: number, dir: -1 | 1) {
    const next = idx + dir;
    if (next < 0 || next >= waypoints.length) return;
    const copy = [...waypoints];
    [copy[idx], copy[next]] = [copy[next], copy[idx]];
    setWaypoints(copy.map((w, i) => ({ ...w, seq: i })));
  }

  async function handleUploadMission() {
    try {
      const res = await gcsApi.uploadMission({
        name: missionName,
        rtl_on_complete: rtlOnComplete,
        default_alt_m: defaultAlt,
        default_speed_mps: defaultSpeed,
        waypoints: waypoints.map((w, idx) => ({ ...w, seq: idx })),
      });
      pushToast({ title: `Mission uploaded (${res.mode})`, description: res.message, variant: 'success' });
      await missionsQuery.refetch();
      onRefresh();
    } catch (e) {
      pushToast({ title: 'Mission validation/upload failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
      <div className="xl:col-span-7 space-y-4">
        <Card className="border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Interactive Waypoint Map</CardTitle>
            <CardDescription>Click anywhere on the map to append a waypoint at default altitude/speed.</CardDescription>
          </CardHeader>
          <CardContent>
            <DroneLiveMap
              telemetry={state.telemetry}
              waypoints={waypoints}
              heightClass="h-[460px]"
              onMapSelect={addWaypoint}
              selectHint="Click map to drop waypoint"
            />
          </CardContent>
        </Card>

        {/* Active / Uploaded Missions */}
        <Card className="border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Uploaded Missions &amp; Progress</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {state.telemetry.mission.total_waypoints > 0 && (
              <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs font-mono-tech flex justify-between">
                <span>
                  Active FC Mission Progress: WP {state.telemetry.mission.waypoint_index + 1} / {state.telemetry.mission.total_waypoints}
                </span>
                <span>{state.telemetry.mission.active ? 'RUNNING' : state.telemetry.mission.paused ? 'PAUSED' : 'STANDBY'}</span>
              </div>
            )}
            {(missionsQuery.data?.missions ?? []).slice(0, 5).map((m) => (
              <div key={m.id} className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg bg-slate-900 border border-slate-800 text-xs">
                <div>
                  <div className="font-semibold flex items-center gap-2">
                    {m.name}
                    <Badge variant={m.is_simulated ? 'simulated' : 'default'}>{m.is_simulated ? 'SIM' : 'HW'}</Badge>
                    <Badge variant="outline">{m.status}</Badge>
                  </div>
                  <div className="text-[11px] text-slate-400 font-mono-tech">
                    {m.waypoints.length} WPs | {m.total_distance_m}m | ~{Math.round(m.estimated_duration_s)}s | RTL: {m.rtl_on_complete ? 'ON' : 'OFF'}
                  </div>
                </div>
                <div className="flex gap-1.5">
                  <Button
                    size="sm"
                    onClick={() =>
                      gcsApi
                        .startMission(m.id)
                        .then((r) => {
                          pushToast({ title: 'Mission started', description: r.ack_message, variant: 'success' });
                          void missionsQuery.refetch();
                          onRefresh();
                        })
                        .catch((e) => pushToast({ title: 'Start failed', description: (e as Error).message, variant: 'destructive' }))
                    }
                  >
                    <Play className="h-3 w-3" /> Start
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      gcsApi
                        .pauseMission(m.id)
                        .then(() => {
                          void missionsQuery.refetch();
                          onRefresh();
                        })
                    }
                  >
                    <Pause className="h-3 w-3" /> Pause
                  </Button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      {/* Right Column: Mission Settings & Waypoint Table */}
      <div className="xl:col-span-5 space-y-4">
        <Card className="border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Mission Parameters &amp; Validation</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="text-slate-400">Mission Name</label>
              <input
                value={missionName}
                onChange={(e) => setMissionName(e.target.value)}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-slate-400">Default Alt (m)</span>
                <input
                  type="number"
                  value={defaultAlt}
                  onChange={(e) => setDefaultAlt(Number(e.target.value))}
                  className="w-full rounded-md border border-border bg-background px-2 py-1 font-mono-tech"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400">Default Speed (m/s)</span>
                <input
                  type="number"
                  value={defaultSpeed}
                  onChange={(e) => setDefaultSpeed(Number(e.target.value))}
                  className="w-full rounded-md border border-border bg-background px-2 py-1 font-mono-tech"
                />
              </label>
            </div>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={rtlOnComplete} onChange={(e) => setRtlOnComplete(e.target.checked)} />
              <span>Return-to-Home (RTL) after final waypoint</span>
            </label>

            <div className="max-h-72 overflow-y-auto space-y-2 pr-1">
              {waypoints.map((wp, idx) => (
                <div key={idx} className="p-2 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-tech font-bold text-amber-400">
                      WP #{idx + 1}: {wp.lat.toFixed(5)}, {wp.lon.toFixed(5)}
                    </span>
                    <div className="flex items-center gap-1">
                      <button type="button" onClick={() => moveWaypoint(idx, -1)} className="p-1 hover:bg-slate-800 rounded">
                        <ArrowUp className="h-3 w-3" />
                      </button>
                      <button type="button" onClick={() => moveWaypoint(idx, 1)} className="p-1 hover:bg-slate-800 rounded">
                        <ArrowDown className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setWaypoints((p) => p.filter((_, i) => i !== idx).map((w, i) => ({ ...w, seq: i })))}
                        className="p-1 hover:bg-red-500/20 text-red-400 rounded"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                  <div className="grid grid-cols-3 gap-1.5">
                    <input
                      type="number"
                      value={wp.alt_m}
                      onChange={(e) =>
                        setWaypoints((p) => p.map((item, i) => (i === idx ? { ...item, alt_m: Number(e.target.value) } : item)))
                      }
                      className="rounded border border-border bg-background px-1.5 py-1 font-mono-tech"
                      title="Altitude (m)"
                    />
                    <input
                      type="number"
                      value={wp.speed_mps}
                      onChange={(e) =>
                        setWaypoints((p) => p.map((item, i) => (i === idx ? { ...item, speed_mps: Number(e.target.value) } : item)))
                      }
                      className="rounded border border-border bg-background px-1.5 py-1 font-mono-tech"
                      title="Speed (m/s)"
                    />
                    <select
                      value={wp.action}
                      onChange={(e) =>
                        setWaypoints((p) =>
                          p.map((item, i) =>
                            i === idx ? { ...item, action: e.target.value as GCSWaypoint['action'] } : item
                          )
                        )
                      }
                      className="rounded border border-border bg-background px-1 py-1 font-mono-tech"
                    >
                      <option value="WAYPOINT">WAYPOINT</option>
                      <option value="TAKEOFF">TAKEOFF</option>
                      <option value="LOITER">LOITER</option>
                      <option value="RTL">RTL</option>
                      <option value="LAND">LAND</option>
                    </select>
                  </div>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap gap-2 pt-2">
              <Button
                size="sm"
                variant="outline"
                onClick={() => addWaypoint(state.telemetry.home.lat + 0.0012, state.telemetry.home.lon + 0.0012)}
              >
                <Plus className="h-3.5 w-3.5" /> Add WP
              </Button>
              <Button size="sm" onClick={handleUploadMission} disabled={waypoints.length === 0}>
                <Upload className="h-3.5 w-3.5" /> Validate &amp; Upload Mission
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
