import { AlertTriangle, BatteryCharging, Flame } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import type { GCSBattery } from '../types';

export function GCSBatteryCard({ battery }: { battery: GCSBattery }) {
  const pct = battery.percentage;
  const barColor =
    battery.warnings.critical_battery
      ? 'bg-red-500'
      : battery.warnings.low_voltage_or_soc
        ? 'bg-amber-500'
        : 'bg-emerald-500';

  return (
    <Card className="border-slate-700/70 bg-slate-950/90">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-sm flex items-center gap-2">
              <BatteryCharging className="h-4 w-4 text-emerald-400" />
              {battery.spec.configuration} {battery.spec.chemistry} Pack ({battery.spec.nominal_voltage_v}V / {battery.spec.capacity_ah}Ah / {battery.spec.energy_wh}Wh)
            </CardTitle>
            <CardDescription>Source: {battery.source}</CardDescription>
          </div>
          <div className="flex items-center gap-1.5">
            {battery.simulated && <Badge variant="simulated">SIMULATION</Badge>}
            <Badge variant={battery.warnings.critical_battery ? 'destructive' : battery.warnings.low_voltage_or_soc ? 'warning' : 'default'}>
              {battery.charging_status}
            </Badge>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 font-mono-tech">
          <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
            <div className="text-[10px] text-slate-400">PACK VOLTAGE</div>
            <div className="text-lg font-bold text-slate-100">
              {battery.voltage_v !== null ? `${battery.voltage_v.toFixed(2)} V` : 'N/A'}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
            <div className="text-[10px] text-slate-400">STATE OF CHARGE</div>
            <div className="text-lg font-bold text-emerald-400">
              {pct !== null ? `${pct.toFixed(1)}%` : 'N/A'}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
            <div className="text-[10px] text-slate-400">CURRENT DRAW</div>
            <div className="text-lg font-bold text-sky-400">
              {battery.current_a !== null ? `${battery.current_a.toFixed(2)} A` : 'N/A'}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
            <div className="text-[10px] text-slate-400">EST. FLIGHT LEFT</div>
            <div className="text-lg font-bold text-amber-400">
              {battery.estimated_remaining_flight_min !== null ? `${battery.estimated_remaining_flight_min} min` : 'N/A'}
            </div>
          </div>
        </div>

        {/* SoC Progress Bar */}
        <div className="space-y-1">
          <div className="h-2.5 w-full rounded-full bg-slate-800 overflow-hidden">
            <div className={`h-full ${barColor} transition-all`} style={{ width: `${Math.max(0, Math.min(100, pct ?? 0))}%` }} />
          </div>
          <div className="flex justify-between text-[11px] font-mono-tech text-slate-400">
            <span>
              Remaining: {battery.remaining_capacity_ah !== null ? `${battery.remaining_capacity_ah} Ah (${battery.remaining_energy_wh} Wh)` : 'N/A'}
            </span>
            <span className="inline-flex items-center gap-1">
              <Flame className="h-3 w-3 text-amber-400" />
              Temp: {battery.temperature_c !== null ? `${battery.temperature_c.toFixed(1)}°C` : 'N/A'}
            </span>
          </div>
        </div>

        {/* Individual Cells: ONLY rendered when real BMS/MAVLink cell telemetry is available */}
        {battery.cell_telemetry_available && battery.cells_v ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {battery.cells_v.map((cv, idx) => (
              <div key={idx} className="p-2 rounded-lg bg-slate-900 border border-slate-800 text-xs font-mono-tech">
                <div className="text-[10px] text-slate-400">CELL {idx + 1}</div>
                <div className="font-bold text-emerald-300">{cv.toFixed(3)} V</div>
              </div>
            ))}
          </div>
        ) : (
          <div className="rounded-lg border border-dashed border-slate-700 px-3 py-2 text-xs text-slate-400">
            Individual cell voltages not reported by active BMS/MAVLink stream (not fabricated).
          </div>
        )}

        {(battery.warnings.low_voltage_or_soc || battery.warnings.critical_battery || battery.warnings.high_temperature) && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {battery.warnings.critical_battery && <span>CRITICAL BATTERY WARNING — LAND / RTL NOW.</span>}
            {!battery.warnings.critical_battery && battery.warnings.low_voltage_or_soc && (
              <span>LOW BATTERY WARNING — PLAN RTL.</span>
            )}
            {battery.warnings.high_temperature && <span>HIGH TEMPERATURE WARNING.</span>}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
