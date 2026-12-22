import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  BatteryCharging,
  Calculator,
  Code2,
  Cpu,
  Flame,
  ShieldAlert,
  Thermometer,
  Zap,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch } from '@/lib/api';
import { useBMSTelemetry } from '@/hooks/useBMSTelemetry';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { SimulatedBadge } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';

export function DroneBMSPage() {
  const { apiUrl, pushToast } = useAppStore();
  const { snapshot, history, wsConnected, refetch } = useBMSTelemetry();

  // Configurable protection threshold editor
  const [ovp, setOvp] = useState(4.3);
  const [uvp, setUvp] = useState(2.4);
  const [ocp, setOcp] = useState(40.0);
  const [otp, setOtp] = useState(55.0);
  const [imbalance, setImbalance] = useState(0.3);

  // Endurance calculator state
  const [calcPayloadKg, setCalcPayloadKg] = useState(0.8);
  const [calcSpeedMps, setCalcSpeedMps] = useState(9.0);
  const [calcWindMps, setCalcWindMps] = useState(3.0);
  const [calcSocPct, setCalcSocPct] = useState(85);
  const [calcBasePowerW, setCalcBasePowerW] = useState(195);

  const schemaQuery = useQuery<Record<string, unknown>>({
    queryKey: ['bms-schema', apiUrl],
    queryFn: () => apiFetch<Record<string, unknown>>('/bms/schema'),
    retry: 1,
  });

  const isSim = Boolean(snapshot?.is_simulated);

  const enduranceCalc = useMemo(() => {
    const packWh = 148.0;
    const usableWh = packWh * (calcSocPct / 100) * 0.9; // 10% RTH buffer
    const effectiveDrawW =
      calcBasePowerW + calcPayloadKg * 38 + Math.max(0, calcSpeedMps - 8) * 9 + calcWindMps * 7.5;
    const flightMinutes = (usableWh / Math.max(effectiveDrawW, 40)) * 60;
    const rangeKm = (calcSpeedMps * flightMinutes * 60) / 1000;
    return {
      effectiveDrawW: Math.round(effectiveDrawW),
      flightMinutes: flightMinutes.toFixed(1),
      rangeKm: rangeKm.toFixed(1),
    };
  }, [calcBasePowerW, calcPayloadKg, calcSpeedMps, calcWindMps, calcSocPct]);

  async function toggleSimulator(enabled: boolean) {
    try {
      await apiFetch('/bms/simulator', {
        method: 'POST',
        body: JSON.stringify({ enabled }),
      });
      await refetch();
      pushToast({
        title: enabled ? 'BMS Simulator Enabled' : 'BMS Simulator Disabled',
        variant: enabled ? 'warning' : 'default',
      });
    } catch (e) {
      pushToast({ title: 'Simulator toggle failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function injectFault(fault: string) {
    try {
      await apiFetch('/bms/simulator', {
        method: 'POST',
        body: JSON.stringify({ enabled: true, inject_fault: fault }),
      });
      await refetch();
      pushToast({
        title: fault === 'none' ? 'Fault cleared' : `Injected ${fault.toUpperCase()} test fault`,
        variant: fault === 'none' ? 'success' : 'warning',
      });
    } catch (e) {
      pushToast({ title: 'Fault injection failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function saveThresholds() {
    try {
      await apiFetch('/bms/thresholds', {
        method: 'PUT',
        body: JSON.stringify({
          ovp_v: ovp,
          uvp_v: uvp,
          ocp_a: ocp,
          otp_c: otp,
          imbalance_v: imbalance,
        }),
      });
      await refetch();
      pushToast({ title: 'BMS protection thresholds updated', variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Update failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  const cells = snapshot?.cells_v ?? [];
  const balancing = snapshot?.balancing_channels ?? [false, false, false, false];
  const temps = snapshot?.temperatures_c ?? {};
  const prot = snapshot?.protections;

  const chartData = history.map((h) => ({
    time: new Date(h.timestamp * 1000).toLocaleTimeString([], { minute: '2-digit', second: '2-digit' }),
    voltage: h.voltage_v,
    current: h.current_a,
    temp: h.max_temp_c,
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold">Drone &amp; Battery Management System (BMS)</h1>
          <p className="text-xs text-muted-foreground mt-0.5">
            ESP32-S3 (TI BQ76930 + INA228) · 4S2P Li-ion (8× 21700 5000 mAh, 14.8V nom / 16.8V max, ~148 Wh, 40A cont.)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <SimulatedBadge isSimulated={isSim} />
          <Badge variant={wsConnected ? 'default' : 'secondary'}>
            {wsConnected ? 'WS /ws/telemetry Live' : 'HTTP Polling'}
          </Badge>
          <Button
            size="sm"
            variant={snapshot?.source === 'simulator' ? 'warning' : 'outline'}
            onClick={() => toggleSimulator(!(snapshot?.source === 'simulator'))}
          >
            <Cpu className="h-3.5 w-3.5" />
            {snapshot?.source === 'simulator' ? 'Disable Simulator' : 'Enable Simulator'}
          </Button>
        </div>
      </div>

      {/* RTH Reserve Warning Banner */}
      {snapshot?.flight_estimate?.rth_warning && (
        <div className="rounded-xl border border-red-500/50 bg-red-500/15 px-4 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-sm text-red-300">
            <AlertTriangle className="h-5 w-5 text-red-400 shrink-0" />
            <span>
              <strong>Return-To-Home Reserve Warning:</strong> Estimated flight time ({snapshot.flight_estimate.remaining_min}m) is near or below the {snapshot.flight_estimate.rth_reserve_min}m RTH reserve!
            </span>
          </div>
          <SimulatedBadge isSimulated={isSim} />
        </div>
      )}

      {!snapshot?.connected ? (
        <Card className="border-dashed">
          <CardContent className="py-10 text-center space-y-3">
            <BatteryCharging className="h-10 w-10 mx-auto text-muted-foreground" />
            <div className="font-semibold">No ESP32-S3 BMS Hardware Connected</div>
            <p className="text-xs text-muted-foreground max-w-md mx-auto">
              Push real JSON telemetry to <code className="font-mono-tech">POST /bms/ingest</code> from your ESP32-S3 bridge, or enable Simulator mode to inspect widgets.
            </p>
            <Button onClick={() => toggleSimulator(true)}>Enable BMS Simulator</Button>
          </CardContent>
        </Card>
      ) : (
        <>
          {/* Pack Summary KPIs */}
          <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
            <Card className="glass-card">
              <CardHeader className="pb-1">
                <CardDescription className="flex justify-between">
                  <span>Pack Voltage</span>
                  <SimulatedBadge isSimulated={isSim} label="SIM" />
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="font-display text-2xl font-bold text-emerald-400">
                  {snapshot.pack?.voltage_v.toFixed(2)} V
                </div>
                <div className="text-[11px] text-muted-foreground">Nom 14.8V / Max 16.8V</div>
              </CardContent>
            </Card>

            <Card className="glass-card">
              <CardHeader className="pb-1">
                <CardDescription className="flex justify-between">
                  <span>Current (INA228)</span>
                  <SimulatedBadge isSimulated={isSim} label="SIM" />
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="font-display text-2xl font-bold">{snapshot.pack?.current_a.toFixed(1)} A</div>
                <div className="text-[11px] text-muted-foreground">Limit: 40.0 A cont.</div>
              </CardContent>
            </Card>

            <Card className="glass-card">
              <CardHeader className="pb-1">
                <CardDescription className="flex justify-between">
                  <span>Power Draw</span>
                  <SimulatedBadge isSimulated={isSim} label="SIM" />
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="font-display text-2xl font-bold">{snapshot.pack?.power_w.toFixed(0)} W</div>
                <div className="text-[11px] text-muted-foreground">148 Wh Pack</div>
              </CardContent>
            </Card>

            <Card className="glass-card">
              <CardHeader className="pb-1">
                <CardDescription className="flex justify-between">
                  <span>State of Charge</span>
                  <SimulatedBadge isSimulated={isSim} label="SIM" />
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="font-display text-2xl font-bold text-emerald-400">
                  {snapshot.pack?.soc_pct.toFixed(1)}%
                </div>
                <div className="text-[11px] text-muted-foreground">SoH: {snapshot.pack?.soh_pct}%</div>
              </CardContent>
            </Card>

            <Card className="glass-card">
              <CardHeader className="pb-1">
                <CardDescription className="flex justify-between">
                  <span>Cell Imbalance ΔV</span>
                  <SimulatedBadge isSimulated={isSim} label="SIM" />
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div
                  className={`font-display text-2xl font-bold ${
                    (snapshot.cell_delta_v ?? 0) >= imbalance ? 'text-red-400' : 'text-emerald-400'
                  }`}
                >
                  {((snapshot.cell_delta_v ?? 0) * 1000).toFixed(0)} mV
                </div>
                <div className="text-[11px] text-muted-foreground">Max Δ: {(imbalance * 1000).toFixed(0)} mV</div>
              </CardContent>
            </Card>

            <Card className="glass-card">
              <CardHeader className="pb-1">
                <CardDescription className="flex justify-between">
                  <span>Est. Endurance</span>
                  <SimulatedBadge isSimulated={isSim} label="SIM" />
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="font-display text-2xl font-bold">
                  {snapshot.flight_estimate?.remaining_min} min
                </div>
                <div className="text-[11px] text-muted-foreground">
                  RTH Reserve: {snapshot.flight_estimate?.rth_reserve_min}m
                </div>
              </CardContent>
            </Card>
          </div>

          {/* 4S Cell Voltages + Temperatures + Protections */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card className="glass-card">
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <Zap className="h-4 w-4 text-emerald-400" />
                    4S Cell Voltages (BQ76930)
                  </CardTitle>
                  <CardDescription>Individual series cell balance &amp; bleed status</CardDescription>
                </div>
                <SimulatedBadge isSimulated={isSim} />
              </CardHeader>
              <CardContent className="space-y-3">
                {cells.map((v, i) => {
                  const pct = Math.max(0, Math.min(100, ((v - 2.4) / (4.25 - 2.4)) * 100));
                  const warn = v >= ovp || v <= uvp;
                  return (
                    <div key={i} className="space-y-1">
                      <div className="flex items-center justify-between text-xs font-mono-tech">
                        <span>Cell {i + 1}</span>
                        <div className="flex items-center gap-2">
                          {balancing[i] && <Badge variant="warning">BALANCING</Badge>}
                          <span className={warn ? 'text-red-400 font-bold' : 'text-emerald-400 font-bold'}>
                            {v.toFixed(3)} V
                          </span>
                        </div>
                      </div>
                      <div className="h-2 rounded-full bg-secondary overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all ${warn ? 'bg-red-500' : 'bg-emerald-500'}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </CardContent>
            </Card>

            <Card className="glass-card">
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <Thermometer className="h-4 w-4 text-amber-400" />
                    Thermal Sensors
                  </CardTitle>
                  <CardDescription>NTC bank, AFE IC, and MOSFET temps</CardDescription>
                </div>
                <SimulatedBadge isSimulated={isSim} />
              </CardHeader>
              <CardContent className="grid grid-cols-2 gap-3">
                {Object.entries(temps).map(([name, val]) => (
                  <div key={name} className="rounded-lg border border-border/70 p-3">
                    <div className="text-[11px] font-mono-tech text-muted-foreground uppercase">{name}</div>
                    <div
                      className={`font-display text-xl font-bold mt-1 ${
                        val >= otp ? 'text-red-400' : val >= otp - 8 ? 'text-amber-400' : 'text-foreground'
                      }`}
                    >
                      {val.toFixed(1)} °C
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card className="glass-card">
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <ShieldAlert className="h-4 w-4 text-amber-400" />
                    BMS Protections &amp; Test Faults
                  </CardTitle>
                  <CardDescription>OVP / UVP / OCP / OTP / Imbalance</CardDescription>
                </div>
                <SimulatedBadge isSimulated={isSim} />
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex flex-wrap gap-2">
                  {prot &&
                    Object.entries(prot).map(([key, tripped]) => (
                      <Badge key={key} variant={tripped ? 'destructive' : 'default'}>
                        {key.toUpperCase()}: {tripped ? 'TRIPPED' : 'OK'}
                      </Badge>
                    ))}
                </div>

                {snapshot.source === 'simulator' && (
                  <div className="space-y-1.5 pt-2 border-t border-border/60">
                    <div className="text-[11px] font-mono-tech text-muted-foreground">Simulator Fault Injection:</div>
                    <div className="flex flex-wrap gap-1.5">
                      {['ovp', 'uvp', 'ocp', 'otp', 'imbalance', 'none'].map((f) => (
                        <button
                          key={f}
                          onClick={() => injectFault(f)}
                          className="px-2 py-1 rounded border border-border text-[11px] font-mono-tech hover:bg-secondary uppercase"
                        >
                          {f === 'none' ? 'Clear' : f}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card className="glass-card">
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <div>
                  <CardTitle>Pack Voltage &amp; Current History</CardTitle>
                  <CardDescription>Rolling 1-second telemetry</CardDescription>
                </div>
                <SimulatedBadge isSimulated={isSim} />
              </CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                    <XAxis dataKey="time" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Area type="monotone" dataKey="voltage" stroke="#10b981" fill="#10b981" fillOpacity={0.2} name="Voltage (V)" />
                    <Area type="monotone" dataKey="current" stroke="#f59e0b" fill="#f59e0b" fillOpacity={0.15} name="Current (A)" />
                  </AreaChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card className="glass-card">
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <Flame className="h-4 w-4 text-amber-400" /> Max Temperature History
                  </CardTitle>
                  <CardDescription>Peak sensor temperature (°C)</CardDescription>
                </div>
                <SimulatedBadge isSimulated={isSim} />
              </CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                    <XAxis dataKey="time" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Area type="monotone" dataKey="temp" stroke="#ef4444" fill="#ef4444" fillOpacity={0.18} name="Max Temp (°C)" />
                  </AreaChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </div>
        </>
      )}

      {/* Configurable Thresholds + Endurance Calculator */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="glass-card">
          <CardHeader>
            <CardTitle>Protection Thresholds</CardTitle>
            <CardDescription>Defaults: OVP 4.3V/cell, UVP 2.4V/cell, OTP 55°C, Imbalance 0.3V</CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
            <div>
              <label className="text-muted-foreground font-mono-tech">OVP (V/cell)</label>
              <input type="number" step="0.05" value={ovp} onChange={(e) => setOvp(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
            </div>
            <div>
              <label className="text-muted-foreground font-mono-tech">UVP (V/cell)</label>
              <input type="number" step="0.05" value={uvp} onChange={(e) => setUvp(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
            </div>
            <div>
              <label className="text-muted-foreground font-mono-tech">OCP (A)</label>
              <input type="number" step="1" value={ocp} onChange={(e) => setOcp(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
            </div>
            <div>
              <label className="text-muted-foreground font-mono-tech">OTP (°C)</label>
              <input type="number" step="1" value={otp} onChange={(e) => setOtp(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
            </div>
            <div>
              <label className="text-muted-foreground font-mono-tech">Imbalance (V)</label>
              <input type="number" step="0.05" value={imbalance} onChange={(e) => setImbalance(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
            </div>
            <div className="flex items-end">
              <Button onClick={saveThresholds} className="w-full" size="sm">Apply Thresholds</Button>
            </div>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Calculator className="h-4 w-4 text-emerald-400" /> Endurance Calculator (148 Wh 4S2P)
            </CardTitle>
            <CardDescription>Estimate flight time with 10% RTH safety margin</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
              <div>
                <label className="text-muted-foreground font-mono-tech">Payload (kg)</label>
                <input type="number" step="0.1" value={calcPayloadKg} onChange={(e) => setCalcPayloadKg(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
              </div>
              <div>
                <label className="text-muted-foreground font-mono-tech">Cruise Speed (m/s)</label>
                <input type="number" step="0.5" value={calcSpeedMps} onChange={(e) => setCalcSpeedMps(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
              </div>
              <div>
                <label className="text-muted-foreground font-mono-tech">Headwind (m/s)</label>
                <input type="number" step="0.5" value={calcWindMps} onChange={(e) => setCalcWindMps(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
              </div>
              <div>
                <label className="text-muted-foreground font-mono-tech">Start SoC (%)</label>
                <input type="number" min={10} max={100} value={calcSocPct} onChange={(e) => setCalcSocPct(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
              </div>
              <div>
                <label className="text-muted-foreground font-mono-tech">Avg Hover Power (W)</label>
                <input type="number" step="10" value={calcBasePowerW} onChange={(e) => setCalcBasePowerW(Number(e.target.value))} className="mt-1 w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-center">
              <div>
                <div className="text-[11px] text-muted-foreground">Est. Draw</div>
                <div className="font-display text-lg font-bold">{enduranceCalc.effectiveDrawW} W</div>
              </div>
              <div>
                <div className="text-[11px] text-muted-foreground">Safe Flight</div>
                <div className="font-display text-lg font-bold text-emerald-400">{enduranceCalc.flightMinutes} min</div>
              </div>
              <div>
                <div className="text-[11px] text-muted-foreground">Est. Range</div>
                <div className="font-display text-lg font-bold">{enduranceCalc.rangeKm} km</div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* ESP32-S3 JSON Interface Spec */}
      <Card className="glass-card">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Code2 className="h-4 w-4 text-emerald-400" /> ESP32-S3 (BQ76930 + INA228) JSON Interface
          </CardTitle>
          <CardDescription>Send this payload via HTTP POST /bms/ingest, MQTT bridge, or USB Serial bridge</CardDescription>
        </CardHeader>
        <CardContent>
          <pre className="rounded-xl bg-background/80 border border-border p-4 text-xs font-mono-tech overflow-x-auto">
            {JSON.stringify(schemaQuery.data ?? { loading: true }, null, 2)}
          </pre>
        </CardContent>
      </Card>
    </div>
  );
}
