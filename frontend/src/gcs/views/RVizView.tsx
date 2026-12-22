import { Box, GitBranch, Navigation } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import type { GCSStateSnapshot, GCSWildlifeResponse, ROS2DiagnosticsResponse } from '../types';

export function RVizView({
  state,
  diagnostics,
  wildlife,
}: {
  state: GCSStateSnapshot;
  diagnostics?: ROS2DiagnosticsResponse;
  wildlife?: GCSWildlifeResponse;
}) {
  const enu = diagnostics?.enu_frame ?? { east_m: 0, north_m: 0, up_m: state.telemetry.relative_alt_m ?? 0, method: 'local' };
  const tfFrames = diagnostics?.tf_frames ?? ['map', 'odom', 'base_link', 'camera_optical_frame', 'gps_link'];
  const pathPts = state.telemetry.path.slice(-40);
  const homeLat = state.telemetry.home.lat;
  const homeLon = state.telemetry.home.lon;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Local ENU 2D/3D Projection Canvas */}
        <Card className="lg:col-span-7 border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle className="text-sm flex items-center gap-2">
                  <Box className="h-4 w-4 text-emerald-400" /> RViz2 Local ENU Coordinate View (`Fixed Frame: map`)
                </CardTitle>
                <CardDescription>
                  Config: <code>GCS/ros2_ws/src/drone_mapping/rviz/drone_gcs.rviz</code> | Method: {enu.method}
                </CardDescription>
              </div>
              <Badge variant={diagnostics?.rosbridge_connected ? 'default' : 'simulated'}>
                {diagnostics?.rosbridge_connected ? 'ROSBRIDGE LIVE' : state.telemetry.mode}
              </Badge>
            </div>
          </CardHeader>
          <CardContent>
            <div className="relative h-[360px] rounded-xl border border-slate-800 bg-slate-900 overflow-hidden">
              <svg viewBox="-220 -180 440 360" className="w-full h-full">
                {/* Grid lines */}
                {[-150, -100, -50, 0, 50, 100, 150].map((v) => (
                  <g key={v}>
                    <line x1={v} y1={-180} x2={v} y2={180} stroke="#1e293b" strokeWidth="1" />
                    <line x1={-220} y1={v} x2={220} y2={v} stroke="#1e293b" strokeWidth="1" />
                  </g>
                ))}
                {/* Home Axis */}
                <line x1={0} y1={0} x2={30} y2={0} stroke="#ef4444" strokeWidth="2" />
                <line x1={0} y1={0} x2={0} y2={-30} stroke="#22c55e" strokeWidth="2" />
                <circle cx={0} cy={0} r={5} fill="#0ea5e9" />

                {/* Trajectory Polyline in local ENU meters */}
                {pathPts.length > 1 && (
                  <polyline
                    fill="none"
                    stroke="#10b981"
                    strokeWidth="2"
                    points={pathPts
                      .map((p) => {
                        const x = (p.lon - homeLon) * 111320 * Math.cos((homeLat * Math.PI) / 180) * 0.6;
                        const y = -(p.lat - homeLat) * 111320 * 0.6;
                        return `${x.toFixed(1)},${y.toFixed(1)}`;
                      })
                      .join(' ')}
                  />
                )}

                {/* Wildlife Markers in ENU */}
                {(wildlife?.detections ?? [])
                  .filter((d) => d.gps_lat !== null && d.gps_lon !== null)
                  .slice(0, 20)
                  .map((d) => {
                    const x = ((d.gps_lon! - homeLon) * 111320 * Math.cos((homeLat * Math.PI) / 180)) * 0.6;
                    const y = -((d.gps_lat! - homeLat) * 111320) * 0.6;
                    return <circle key={d.id} cx={x} cy={y} r={4.5} fill="#ef4444" stroke="#fff" strokeWidth="1" />;
                  })}

                {/* Drone RobotModel proxy + heading arrow */}
                <g transform={`translate(${(enu.east_m * 0.6).toFixed(1)}, ${(-enu.north_m * 0.6).toFixed(1)}) rotate(${state.telemetry.heading_deg})`}>
                  <polygon points="0,-12 9,9 0,4 -9,9" fill="#10b981" stroke="#ecfdf5" strokeWidth="1.5" />
                  <polygon points="0,0 -24,-34 24,-34" fill="#10b981" fillOpacity="0.12" stroke="#10b981" strokeDasharray="3 3" strokeWidth="1" />
                </g>
              </svg>
              <div className="absolute bottom-2 left-3 right-3 flex justify-between text-[11px] font-mono-tech text-slate-300 bg-black/60 px-2.5 py-1 rounded">
                <span>ENU E: {enu.east_m}m | N: {enu.north_m}m | U: {enu.up_m}m</span>
                <span>HDG {state.telemetry.heading_deg.toFixed(0)}°</span>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* TF2 Tree & Desktop RViz2 Launch */}
        <Card className="lg:col-span-5 border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2">
              <GitBranch className="h-4 w-4 text-sky-400" /> TF2 Frames &amp; RViz2 Displays
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="space-y-1.5 font-mono-tech">
              {tfFrames.map((f, idx) => (
                <div key={f} className="flex items-center gap-2 p-2 rounded bg-slate-900 border border-slate-800">
                  <Navigation className="h-3.5 w-3.5 text-emerald-400" />
                  <span>{'└─ '.repeat(Math.min(idx, 1))}{f}</span>
                </div>
              ))}
            </div>

            <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 space-y-1.5">
              <div className="font-semibold text-slate-200">Configured RViz2 Displays</div>
              <ul className="list-disc pl-4 text-slate-400 space-y-0.5">
                <li>RobotModel (<code>wildlife_uav.urdf</code>)</li>
                <li>TF + Grid (Fixed Frame: <code>map</code>)</li>
                <li>Path (<code>/drone/flight_path</code>)</li>
                <li>MarkerArray (<code>/wildlife/detection_markers</code>, <code>/drone/markers</code>)</li>
              </ul>
            </div>

            <div className="rounded-lg border border-slate-800 bg-black/60 p-3 font-mono-tech text-[11px] text-emerald-300">
              ros2 launch wildlife_gcs_bringup gcs_sim.launch.py use_rviz:=true
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
