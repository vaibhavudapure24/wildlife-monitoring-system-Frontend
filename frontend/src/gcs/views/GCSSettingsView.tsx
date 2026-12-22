import { useState } from 'react';
import { Radio, ShieldAlert, Volume2 } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { useAppStore } from '@/store/useAppStore';
import { gcsApi } from '../api';
import type { GCSStateSnapshot } from '../types';

export function GCSSettingsView({
  state,
  onRefresh,
}: {
  state: GCSStateSnapshot;
  onRefresh: () => void;
}) {
  const { pushToast } = useAppStore();
  const [transport, setTransport] = useState<'simulation' | 'udp' | 'tcp' | 'serial'>(state.telemetry.transport);
  const [uri, setUri] = useState(transport === 'udp' ? 'udp:0.0.0.0:14550' : transport === 'tcp' ? 'tcp:127.0.0.1:5760' : '/dev/ttyACM0');
  const [baud, setBaud] = useState(57600);
  const [maxAlt, setMaxAlt] = useState(state.safety.max_altitude_m);
  const [maxDist, setMaxDist] = useState(state.safety.max_distance_home_m);

  async function handleConnect() {
    try {
      const res = await gcsApi.connect({
        transport,
        uri: transport === 'simulation' ? undefined : uri,
        baud,
      });
      pushToast({ title: `Connected (${res.mode})`, description: res.uri, variant: 'success' });
      onRefresh();
    } catch (e) {
      pushToast({ title: 'MAVLink connection failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function handleSaveSafety() {
    try {
      await gcsApi.updateSafety({
        max_altitude_m: maxAlt,
        max_distance_home_m: maxDist,
      });
      pushToast({ title: 'Safety bounds updated', variant: 'success' });
      onRefresh();
    } catch (e) {
      pushToast({ title: 'Update failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <Card className="border-slate-700/70 bg-slate-950/90">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm flex items-center gap-2">
            <Radio className="h-4 w-4 text-emerald-400" /> MAVLink Telemetry Transport
          </CardTitle>
          <CardDescription>Supports USB/Serial, UDP (SITL 14550), TCP, and SIMULATION mode.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          <select
            value={transport}
            onChange={(e) => {
              const t = e.target.value as typeof transport;
              setTransport(t);
              if (t === 'udp') setUri('udp:0.0.0.0:14550');
              else if (t === 'tcp') setUri('tcp:127.0.0.1:5760');
              else if (t === 'serial') setUri('/dev/ttyACM0');
            }}
            className="w-full rounded-md border border-border bg-background px-2.5 py-2"
          >
            <option value="simulation">SIMULATION Mode (Safe Development &amp; Testing)</option>
            <option value="udp">UDP MAVLink / SITL (e.g. udp:0.0.0.0:14550)</option>
            <option value="tcp">TCP MAVLink (e.g. tcp:127.0.0.1:5760)</option>
            <option value="serial">USB / Serial Telemetry Radio (e.g. /dev/ttyACM0)</option>
          </select>

          {transport !== 'simulation' && (
            <div className="grid grid-cols-3 gap-2">
              <input
                value={uri}
                onChange={(e) => setUri(e.target.value)}
                className="col-span-2 rounded-md border border-border bg-background px-2.5 py-1.5 font-mono-tech"
                placeholder="MAVLink URI"
              />
              <input
                type="number"
                value={baud}
                onChange={(e) => setBaud(Number(e.target.value))}
                className="rounded-md border border-border bg-background px-2.5 py-1.5 font-mono-tech"
                placeholder="Baud"
              />
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={handleConnect}>
              Connect Link
            </Button>
            <Button
              size="sm"
              variant="destructive"
              onClick={() =>
                gcsApi.disconnect().then(() => {
                  pushToast({ title: 'Telemetry disconnected', variant: 'warning' });
                  onRefresh();
                })
              }
            >
              Test Disconnect
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card className="border-slate-700/70 bg-slate-950/90">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-amber-400" /> Safety Limits, Audio Alerts &amp; Fault Testing
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1">
              <span className="text-slate-400">Max Altitude (m)</span>
              <input
                type="number"
                value={maxAlt}
                onChange={(e) => setMaxAlt(Number(e.target.value))}
                className="w-full rounded-md border border-border bg-background px-2 py-1.5 font-mono-tech"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Max Home Radius (m)</span>
              <input
                type="number"
                value={maxDist}
                onChange={(e) => setMaxDist(Number(e.target.value))}
                className="w-full rounded-md border border-border bg-background px-2 py-1.5 font-mono-tech"
              />
            </label>
          </div>

          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={handleSaveSafety}>
              Save Limits
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                gcsApi
                  .updateSafety({ audio_alerts_enabled: !state.safety.audio_alerts_enabled })
                  .then(onRefresh)
              }
            >
              <Volume2 className="h-3.5 w-3.5" /> Audio Alerts: {state.safety.audio_alerts_enabled ? 'ON' : 'MUTED'}
            </Button>
            <Button
              size="sm"
              variant={state.safety.hardware_control_enabled ? 'warning' : 'outline'}
              onClick={() =>
                gcsApi
                  .updateSafety({ hardware_control_enabled: !state.safety.hardware_control_enabled })
                  .then(onRefresh)
              }
            >
              HW Authorization: {state.safety.hardware_control_enabled ? 'ENABLED' : 'LOCKED'}
            </Button>
          </div>

          {state.telemetry.simulated && (
            <div className="pt-2 border-t border-slate-800 space-y-1.5">
              <div className="text-[11px] font-semibold text-amber-300">Simulation Fault Injection (Testing Only)</div>
              <div className="flex flex-wrap gap-1.5">
                {['low_battery', 'critical_battery', 'gps_loss', 'link_loss', 'high_temp', 'geofence_breach'].map((f) => (
                  <Button
                    key={f}
                    size="sm"
                    variant="outline"
                    onClick={() => void gcsApi.setSimFault(f).then(onRefresh)}
                  >
                    {f}
                  </Button>
                ))}
                <Button size="sm" onClick={() => void gcsApi.setSimFault(null).then(onRefresh)}>
                  Clear Faults
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
