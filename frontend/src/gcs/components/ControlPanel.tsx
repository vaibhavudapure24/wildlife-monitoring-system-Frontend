import { useState } from 'react';
import {
  AlertOctagon,
  ArrowDownToLine,
  ArrowUpFromLine,
  CheckCircle2,
  Home,
  Lock,
  Pause,
  Play,
  ShieldAlert,
  ShieldCheck,
  Unlock,
} from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useAppStore } from '@/store/useAppStore';
import { gcsApi } from '../api';
import type { GCSSafetyConfig, GCSTelemetry } from '../types';

const FLIGHT_MODES = ['STABILIZE', 'ALT_HOLD', 'LOITER', 'GUIDED', 'AUTO', 'RTL', 'LAND'];

export function ControlPanel({
  telemetry,
  safety,
  onExecuted,
}: {
  telemetry: GCSTelemetry;
  safety: GCSSafetyConfig;
  onExecuted?: () => void;
}) {
  const { pushToast } = useAppStore();
  const [takeoffAlt, setTakeoffAlt] = useState(35);
  const [selectedMode, setSelectedMode] = useState(telemetry.flight_mode || 'GUIDED');
  const [pendingConfirm, setPendingConfirm] = useState<{ command: string; label: string; extra?: Record<string, unknown> } | null>(null);
  const [busy, setBusy] = useState(false);
  const [lastAck, setLastAck] = useState<string | null>(null);

  const canAcceptCommands = telemetry.connected && (telemetry.simulated || safety.hardware_control_enabled);

  async function runCommand(command: string, confirmed: boolean, extra: Record<string, unknown> = {}) {
    setBusy(true);
    try {
      const res = await gcsApi.sendCommand({
        command,
        confirmed,
        allow_simulation_execution: true,
        ...extra,
      });
      setLastAck(res.ack_message);
      pushToast({
        title: `${command} (${res.execution_mode})`,
        description: res.ack_message,
        variant: 'success',
      });
      onExecuted?.();
    } catch (e) {
      const msg = (e as Error).message;
      setLastAck(`REJECTED: ${msg}`);
      pushToast({ title: `Command ${command} rejected`, description: msg, variant: 'destructive' });
    } finally {
      setBusy(false);
      setPendingConfirm(null);
    }
  }

  async function toggleHardwareLock() {
    try {
      await gcsApi.updateSafety({ hardware_control_enabled: !safety.hardware_control_enabled });
      onExecuted?.();
      pushToast({
        title: !safety.hardware_control_enabled ? 'Hardware Control Enabled' : 'Hardware Control Locked',
        variant: !safety.hardware_control_enabled ? 'warning' : 'default',
      });
    } catch (e) {
      pushToast({ title: 'Safety update failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  return (
    <Card className="border-slate-700/70 bg-slate-950/90">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-sm flex items-center gap-2">
              {telemetry.simulated ? (
                <ShieldAlert className="h-4 w-4 text-amber-400" />
              ) : (
                <ShieldCheck className="h-4 w-4 text-emerald-400" />
              )}
              Flight Control &amp; Safety Interlocks
            </CardTitle>
            <CardDescription>
              {telemetry.simulated
                ? 'SIMULATION MODE: Virtual state only — real MAVLink hardware commands are blocked.'
                : safety.hardware_control_enabled
                  ? 'LIVE HARDWARE AUTHORIZED: Real MAVLink commands enabled.'
                  : 'HARDWARE LOCKED: Enable operator authorization below before commanding UAV.'}
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <Badge variant={telemetry.connected ? 'default' : 'destructive'}>
              {telemetry.connected ? 'LINK READY' : 'LINK DISCONNECTED'}
            </Badge>
            {!telemetry.simulated && (
              <Button
                size="sm"
                variant={safety.hardware_control_enabled ? 'warning' : 'outline'}
                onClick={toggleHardwareLock}
              >
                {safety.hardware_control_enabled ? <Unlock className="h-3.5 w-3.5" /> : <Lock className="h-3.5 w-3.5" />}
                {safety.hardware_control_enabled ? 'HW Armed' : 'Enable HW Control'}
              </Button>
            )}
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          <Button
            size="sm"
            variant={telemetry.armed ? 'outline' : 'default'}
            disabled={!canAcceptCommands || busy}
            onClick={() =>
              telemetry.armed
                ? runCommand('DISARM', true)
                : setPendingConfirm({ command: 'ARM', label: 'ARM motors' })
            }
          >
            {telemetry.armed ? 'Disarm' : 'Arm UAV'}
          </Button>
          <Button
            size="sm"
            disabled={!canAcceptCommands || busy}
            onClick={() =>
              setPendingConfirm({
                command: 'TAKEOFF',
                label: `Takeoff to ${takeoffAlt}m`,
                extra: { altitude_m: takeoffAlt },
              })
            }
          >
            <ArrowUpFromLine className="h-3.5 w-3.5" /> Takeoff ({takeoffAlt}m)
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={!canAcceptCommands || busy}
            onClick={() => setPendingConfirm({ command: 'LAND', label: 'Land at current GPS position' })}
          >
            <ArrowDownToLine className="h-3.5 w-3.5" /> Land
          </Button>
          <Button
            size="sm"
            variant="warning"
            disabled={!canAcceptCommands || busy}
            onClick={() => setPendingConfirm({ command: 'RTL', label: 'Return to Home Launch (RTL)' })}
          >
            <Home className="h-3.5 w-3.5" /> RTL
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!canAcceptCommands || busy}
            onClick={() => runCommand('HOLD', true)}
          >
            Hold Position
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!canAcceptCommands || busy}
            onClick={() => setPendingConfirm({ command: 'MISSION_START', label: 'Start uploaded mission' })}
          >
            <Play className="h-3.5 w-3.5" /> Mission Start
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!canAcceptCommands || busy}
            onClick={() => runCommand('MISSION_PAUSE', true)}
          >
            <Pause className="h-3.5 w-3.5" /> Mission Pause
          </Button>
          <Button
            size="sm"
            variant="destructive"
            disabled={!telemetry.connected || busy}
            onClick={() => setPendingConfirm({ command: 'EMERGENCY_STOP', label: 'EMERGENCY MOTOR KILL' })}
          >
            <AlertOctagon className="h-3.5 w-3.5" /> E-Stop
          </Button>
        </div>

        {/* Takeoff Alt + Flight Mode Selector */}
        <div className="flex flex-wrap items-center gap-3 pt-1 text-xs">
          <label className="flex items-center gap-2 text-muted-foreground">
            Takeoff Alt (m):
            <input
              type="number"
              min={safety.min_altitude_m}
              max={safety.max_altitude_m}
              value={takeoffAlt}
              onChange={(e) => setTakeoffAlt(Number(e.target.value))}
              className="w-20 rounded-md border border-border bg-background px-2 py-1 text-foreground font-mono-tech"
            />
          </label>
          <div className="flex items-center gap-2">
            <select
              value={selectedMode}
              onChange={(e) => setSelectedMode(e.target.value)}
              className="rounded-md border border-border bg-background px-2 py-1 text-foreground font-mono-tech"
            >
              {FLIGHT_MODES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
            <Button
              size="sm"
              variant="outline"
              disabled={!canAcceptCommands || busy}
              onClick={() =>
                setPendingConfirm({
                  command: 'SET_MODE',
                  label: `Switch flight mode to ${selectedMode}`,
                  extra: { flight_mode: selectedMode },
                })
              }
            >
              Set Mode
            </Button>
          </div>
        </div>

        {/* Confirmation Dialog Box */}
        {pendingConfirm && (
          <div className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-3 flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs text-amber-200">
              Confirm critical command: <span className="font-bold">{pendingConfirm.label}</span>
              {telemetry.simulated && <span className="ml-2 text-amber-300">(SIMULATION ONLY)</span>}
            </div>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="ghost" onClick={() => setPendingConfirm(null)}>
                Cancel
              </Button>
              <Button
                size="sm"
                variant={pendingConfirm.command === 'EMERGENCY_STOP' ? 'destructive' : 'warning'}
                onClick={() => runCommand(pendingConfirm.command, true, pendingConfirm.extra)}
              >
                Confirm Execute
              </Button>
            </div>
          </div>
        )}

        {lastAck && (
          <div className="flex items-center gap-2 rounded-md bg-slate-900 border border-slate-800 px-3 py-2 text-xs font-mono-tech text-slate-300">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
            <span>{lastAck}</span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
