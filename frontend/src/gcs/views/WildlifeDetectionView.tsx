import { useState } from 'react';
import { Crosshair, Download, PawPrint, Sparkles } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, LineChart, Line, CartesianGrid } from 'recharts';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useAppStore } from '@/store/useAppStore';
import { gcsApi, resolveAuthorizedUrl } from '../api';
import type { GCSStateSnapshot, GCSWildlifeResponse } from '../types';

export function WildlifeDetectionView({
  state,
  wildlife,
  onRefresh,
}: {
  state: GCSStateSnapshot;
  wildlife?: GCSWildlifeResponse;
  onRefresh: () => void;
}) {
  const { pushToast } = useAppStore();
  const [simSpecies, setSimSpecies] = useState('elephant');
  const [gimbalPitch, setGimbalPitch] = useState(-45);
  const [geoPreview, setGeoPreview] = useState<{
    uav_gps: { lat: number; lon: number; alt_m: number };
    ground_gps: { target_lat: number; target_lon: number; ground_distance_m: number; slant_range_m: number };
  } | null>(null);

  async function testGeoreference() {
    try {
      const res = await gcsApi.georeferenceBbox({
        bbox: [520, 260, 760, 500],
        image_width: 1280,
        image_height: 720,
        gimbal_pitch_deg: gimbalPitch,
      });
      setGeoPreview(res);
    } catch (e) {
      pushToast({ title: 'Georeference failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function triggerSimDetection() {
    try {
      await gcsApi.simulateWildlife({ species: simSpecies, confidence: 0.92, count: 1 });
      pushToast({ title: `SIMULATION wildlife logged: ${simSpecies}`, variant: 'success' });
      onRefresh();
    } catch (e) {
      pushToast({ title: 'Simulation trigger failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function exportWildlifeReport(fmt: 'csv' | 'pdf') {
    try {
      const rep = await gcsApi.exportReport('daily', fmt);
      const url = resolveAuthorizedUrl(`/report/${rep.id}/download`);
      window.open(url, '_blank', 'noopener');
      pushToast({ title: `Exported ${fmt.toUpperCase()} report`, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Report export failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-display text-lg font-bold flex items-center gap-2">
            <PawPrint className="h-4 w-4 text-emerald-400" /> AI Wildlife Detection &amp; Analytics
          </h2>
          <p className="text-xs text-muted-foreground">
            Strict wildlife-only filter (excludes human/vehicle classes). Powered by existing YOLO backend.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {state.telemetry.simulated && (
            <>
              <select
                value={simSpecies}
                onChange={(e) => setSimSpecies(e.target.value)}
                className="rounded-md border border-border bg-background px-2 py-1 text-xs"
              >
                <option value="elephant">elephant (SIM)</option>
                <option value="tiger">tiger (SIM)</option>
                <option value="deer">deer (SIM)</option>
                <option value="bear">bear (SIM)</option>
                <option value="bird">bird (SIM)</option>
              </select>
              <Button size="sm" variant="outline" onClick={triggerSimDetection}>
                <Sparkles className="h-3.5 w-3.5 text-amber-400" /> Simulate Detection
              </Button>
            </>
          )}
          <Button size="sm" variant="outline" onClick={() => void exportWildlifeReport('csv')}>
            <Download className="h-3.5 w-3.5" /> Export CSV
          </Button>
          <Button size="sm" onClick={() => void exportWildlifeReport('pdf')}>
            <Download className="h-3.5 w-3.5" /> Export PDF
          </Button>
        </div>
      </div>

      {/* Camera-Ray Ground Target Georeferencing */}
      <Card className="border-slate-700/70 bg-slate-950/90">
        <CardHeader className="pb-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="text-sm flex items-center gap-2">
                <Crosshair className="h-4 w-4 text-sky-400" /> Camera-Ray Ground Target Georeferencing
              </CardTitle>
              <CardDescription>
                Projects animal bounding box pixel ray through UAV pose &amp; gimbal pitch to compute actual ground GPS coordinates.
              </CardDescription>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <label className="text-slate-400">
                Gimbal Pitch (°):
                <input
                  type="number"
                  min={-90}
                  max={0}
                  value={gimbalPitch}
                  onChange={(e) => setGimbalPitch(Number(e.target.value))}
                  className="ml-1.5 w-16 rounded border border-border bg-background px-1.5 py-1 font-mono-tech text-foreground"
                />
              </label>
              <Button size="sm" variant="outline" onClick={() => void testGeoreference()}>
                Project Ground GPS
              </Button>
            </div>
          </div>
        </CardHeader>
        {geoPreview && (
          <CardContent className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs font-mono-tech">
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <div className="text-[10px] text-slate-400">UAV POSITION</div>
              <div>{geoPreview.uav_gps.lat.toFixed(6)}, {geoPreview.uav_gps.lon.toFixed(6)}</div>
            </div>
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <div className="text-[10px] text-slate-400">PROJECTED TARGET GPS</div>
              <div className="text-emerald-400 font-bold">
                {geoPreview.ground_gps.target_lat.toFixed(6)}, {geoPreview.ground_gps.target_lon.toFixed(6)}
              </div>
            </div>
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <div className="text-[10px] text-slate-400">GROUND OFFSET</div>
              <div>{geoPreview.ground_gps.ground_distance_m} m</div>
            </div>
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <div className="text-[10px] text-slate-400">SLANT RANGE</div>
              <div>{geoPreview.ground_gps.slant_range_m} m</div>
            </div>
          </CardContent>
        )}
      </Card>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Species-Wise Statistics</CardTitle>
            <CardDescription>Total Wildlife Detections: {wildlife?.total_wildlife_detections ?? 0}</CardDescription>
          </CardHeader>
          <CardContent className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={wildlife?.species_breakdown ?? []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="species" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip />
                <Bar dataKey="count" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card className="border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Date-Wise Detection Trend</CardTitle>
          </CardHeader>
          <CardContent className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={wildlife?.date_breakdown ?? []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip />
                <Line type="monotone" dataKey="count" stroke="#38bdf8" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Wildlife Detections & Tracking Table */}
      <Card className="border-slate-700/70 bg-slate-950/90">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">Geotagged Wildlife Detection Log &amp; Movement Tracking</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-left text-slate-400 font-mono-tech">
                <th className="py-2 pr-3">Species</th>
                <th className="py-2 pr-3">Confidence</th>
                <th className="py-2 pr-3">GPS Location</th>
                <th className="py-2 pr-3">Source</th>
                <th className="py-2">Timestamp</th>
              </tr>
            </thead>
            <tbody>
              {(wildlife?.detections ?? []).slice(0, 25).map((d) => (
                <tr key={d.id} className="border-b border-slate-900">
                  <td className="py-2 pr-3 font-semibold capitalize">
                    {d.species} {d.simulated && <Badge variant="simulated" className="ml-1">SIM</Badge>}
                  </td>
                  <td className="py-2 pr-3 font-mono-tech text-emerald-400">{(d.confidence * 100).toFixed(1)}%</td>
                  <td className="py-2 pr-3 font-mono-tech">
                    {d.gps_lat !== null && d.gps_lon !== null ? `${d.gps_lat.toFixed(5)}, ${d.gps_lon.toFixed(5)}` : 'N/A'}
                  </td>
                  <td className="py-2 pr-3 text-slate-400">{d.camera_id ?? 'uav'}</td>
                  <td className="py-2 text-slate-400">{d.timestamp ? new Date(d.timestamp).toLocaleString() : 'N/A'}</td>
                </tr>
              ))}
              {(wildlife?.detections ?? []).length === 0 && (
                <tr>
                  <td colSpan={5} className="py-6 text-center text-slate-500">
                    No wildlife detections logged yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
}
