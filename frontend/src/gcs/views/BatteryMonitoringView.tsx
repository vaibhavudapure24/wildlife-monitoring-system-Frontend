import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { GCSBatteryCard } from '../components/GCSBatteryCard';
import type { GCSStateSnapshot } from '../types';

export function BatteryMonitoringView({ state }: { state: GCSStateSnapshot }) {
  const { battery, safety } = state;

  return (
    <div className="space-y-4">
      <GCSBatteryCard battery={battery} />

      <Card className="border-slate-700/70 bg-slate-950/90">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">4S2P Lithium-Ion Pack Specifications &amp; Safety Thresholds</CardTitle>
          <CardDescription>Custom UAV endurance battery architecture (BQ76930 + INA228 / MAVLink)</CardDescription>
        </CardHeader>
        <CardContent className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono-tech">
          <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
            <div className="text-[10px] text-slate-400">CONFIGURATION</div>
            <div className="text-sm font-bold">{battery.spec.configuration} {battery.spec.chemistry}</div>
          </div>
          <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
            <div className="text-[10px] text-slate-400">NOMINAL / MAX VOLTAGE</div>
            <div className="text-sm font-bold">{battery.spec.nominal_voltage_v}V / {battery.spec.max_voltage_v}V</div>
          </div>
          <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
            <div className="text-[10px] text-slate-400">CAPACITY / ENERGY</div>
            <div className="text-sm font-bold">{battery.spec.capacity_ah} Ah / {battery.spec.energy_wh} Wh</div>
          </div>
          <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
            <div className="text-[10px] text-slate-400">LOW / CRIT / TEMP THRESHOLDS</div>
            <div className="text-sm font-bold">{safety.low_battery_pct}% / {safety.critical_battery_pct}% / {safety.high_temp_c}°C</div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
