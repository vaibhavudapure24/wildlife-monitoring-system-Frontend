import { Compass, Gauge } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import type { GCSTelemetry } from '../types';

export function FlightHUD({ telemetry }: { telemetry: GCSTelemetry }) {
  const roll = telemetry.attitude.roll_deg ?? 0;
  const pitch = telemetry.attitude.pitch_deg ?? 0;
  const yaw = telemetry.attitude.yaw_deg ?? 0;
  const heading = telemetry.heading_deg ?? 0;
  const alt = telemetry.relative_alt_m ?? telemetry.altitude_m ?? 0;
  const pitchOffset = Math.max(-45, Math.min(45, pitch)) * 1.4;

  return (
    <Card className="border-slate-700/70 bg-slate-950/90">
      <CardHeader className="pb-2">
        <div className="flex items-center justify-between">
          <CardTitle className="text-sm flex items-center gap-2 text-emerald-400">
            <Gauge className="h-4 w-4" /> Primary Flight Display (HUD)
          </CardTitle>
          <span className="text-[11px] font-mono-tech text-slate-400">
            HDG {heading.toFixed(0)}° | ALT {alt.toFixed(1)}m
          </span>
        </div>
      </CardHeader>
      <CardContent className="grid grid-cols-1 md:grid-cols-3 gap-4 items-center">
        {/* Artificial Horizon */}
        <div className="relative h-44 rounded-xl overflow-hidden border border-slate-700 bg-slate-900 select-none">
          <div
            className="absolute inset-[-50%] transition-transform duration-150"
            style={{
              transform: `rotate(${-roll}deg) translateY(${pitchOffset}px)`,
            }}
          >
            <div className="h-1/2 bg-gradient-to-b from-sky-800 to-sky-600/80" />
            <div className="h-0.5 bg-white/90 shadow-[0_0_8px_#fff]" />
            <div className="h-1/2 bg-gradient-to-b from-amber-900/80 to-stone-950" />
          </div>
          {/* Fixed aircraft crosshair */}
          <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
            <div className="w-16 h-0.5 bg-emerald-400 relative">
              <div className="absolute left-1/2 -top-1.5 -translate-x-1/2 w-3 h-3 rounded-full border-2 border-emerald-400" />
            </div>
          </div>
          <div className="absolute bottom-2 left-2 right-2 flex justify-between text-[10px] font-mono-tech text-slate-200 bg-black/50 px-2 py-0.5 rounded">
            <span>ROLL {roll.toFixed(1)}°</span>
            <span>PITCH {pitch.toFixed(1)}°</span>
          </div>
        </div>

        {/* Compass & Heading */}
        <div className="flex flex-col items-center justify-center p-3 rounded-xl border border-slate-800 bg-slate-900/70">
          <div className="relative h-28 w-28 rounded-full border-2 border-emerald-500/40 flex items-center justify-center">
            <span className="absolute top-1 text-[10px] font-mono-tech text-emerald-400">N</span>
            <span className="absolute bottom-1 text-[10px] font-mono-tech text-slate-400">S</span>
            <span className="absolute left-1.5 text-[10px] font-mono-tech text-slate-400">W</span>
            <span className="absolute right-1.5 text-[10px] font-mono-tech text-slate-400">E</span>
            <div
              className="transition-transform duration-150 flex items-center justify-center"
              style={{ transform: `rotate(${heading}deg)` }}
            >
              <Compass className="h-12 w-12 text-emerald-400" />
            </div>
          </div>
          <div className="mt-2 text-xs font-mono-tech text-slate-200">
            HDG <span className="text-emerald-400 font-bold">{heading.toFixed(1)}°</span> | YAW {yaw.toFixed(1)}°
          </div>
        </div>

        {/* Air / Ground / Climb Rates */}
        <div className="grid grid-cols-2 gap-2.5 text-xs font-mono-tech">
          <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
            <div className="text-[10px] text-slate-400">ALTITUDE (REL)</div>
            <div className="text-lg font-bold text-slate-100">{alt.toFixed(1)} m</div>
          </div>
          <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
            <div className="text-[10px] text-slate-400">GROUND SPEED</div>
            <div className="text-lg font-bold text-sky-400">{telemetry.ground_speed_mps.toFixed(1)} m/s</div>
          </div>
          <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
            <div className="text-[10px] text-slate-400">VERTICAL SPEED</div>
            <div className="text-lg font-bold text-amber-400">{telemetry.vertical_speed_mps.toFixed(2)} m/s</div>
          </div>
          <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
            <div className="text-[10px] text-slate-400">HOME DISTANCE</div>
            <div className="text-lg font-bold text-emerald-400">
              {telemetry.distance_from_home_m !== null ? `${telemetry.distance_from_home_m.toFixed(0)} m` : 'N/A'}
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
