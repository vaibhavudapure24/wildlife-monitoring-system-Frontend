import { useState } from 'react';
import { Activity, CheckCircle2, Radio, XCircle } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useAppStore } from '@/store/useAppStore';
import { gcsApi } from '../api';
import type { ROS2DiagnosticsResponse } from '../types';

export function ROS2DiagnosticsView({
  diagnostics,
  onRefresh,
}: {
  diagnostics?: ROS2DiagnosticsResponse;
  onRefresh: () => void;
}) {
  const { pushToast } = useAppStore();
  const [host, setHost] = useState('127.0.0.1');
  const [port, setPort] = useState(9090);

  async function handleConnect() {
    try {
      const res = await gcsApi.connectROS2(host, port);
      pushToast({ title: 'rosbridge connected', description: res.rosbridge_uri, variant: 'success' });
      onRefresh();
    } catch (e) {
      pushToast({ title: 'rosbridge unavailable', description: (e as Error).message, variant: 'warning' });
    }
  }

  const checks = [
    { label: 'DDS / rosbridge', ok: diagnostics?.dds_ok ?? false },
    { label: 'Flight Controller', ok: diagnostics?.fc_connected ?? false },
    { label: 'GPS Fix (>=5 sats)', ok: diagnostics?.gps_ok ?? false },
    { label: 'Camera Stream', ok: diagnostics?.camera_ok ?? false },
    { label: '4S2P Battery Monitor', ok: diagnostics?.battery_ok ?? false },
    { label: 'YOLO Wildlife AI', ok: diagnostics?.ai_inference_ok ?? false },
  ];

  return (
    <div className="space-y-4">
      <Card className="border-slate-700/70 bg-slate-950/90">
        <CardHeader className="pb-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="text-sm flex items-center gap-2">
                <Activity className="h-4 w-4 text-emerald-400" /> ROS 2 Node &amp; Subsystem Diagnostics
              </CardTitle>
              <CardDescription>
                Monitors DDS link, topic publish frequencies (Hz), latency, and hardware/AI availability.
              </CardDescription>
            </div>
            <Badge variant={diagnostics?.rosbridge_connected ? 'default' : 'warning'}>
              {diagnostics?.rosbridge_connected ? 'ROSBRIDGE CONNECTED' : 'ROSBRIDGE OFFLINE'}
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Radio className="h-4 w-4 text-sky-400" />
            <input
              value={host}
              onChange={(e) => setHost(e.target.value)}
              className="w-36 rounded border border-border bg-background px-2 py-1 font-mono-tech"
              placeholder="rosbridge host"
            />
            <input
              type="number"
              value={port}
              onChange={(e) => setPort(Number(e.target.value))}
              className="w-24 rounded border border-border bg-background px-2 py-1 font-mono-tech"
            />
            <Button size="sm" onClick={handleConnect}>Connect rosbridge (9090)</Button>
            <Button size="sm" variant="outline" onClick={() => void gcsApi.disconnectROS2().then(onRefresh)}>Disconnect</Button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs">
            {checks.map((c) => (
              <div key={c.label} className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 flex items-center gap-2">
                {c.ok ? <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" /> : <XCircle className="h-4 w-4 text-red-400 shrink-0" />}
                <span>{c.label}</span>
              </div>
            ))}
          </div>

          {diagnostics?.last_error && !diagnostics.rosbridge_connected && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
              {diagnostics.last_error}
            </div>
          )}

          {/* Topic Frequencies Table */}
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono-tech">
              <thead>
                <tr className="border-b border-slate-800 text-left text-slate-400">
                  <th className="py-2 pr-3">ROS 2 Topic</th>
                  <th className="py-2 pr-3">Frequency (Hz)</th>
                  <th className="py-2">Delay (ms)</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(diagnostics?.topics ?? {}).map(([topic, info]) => (
                  <tr key={topic} className="border-b border-slate-900">
                    <td className="py-1.5 pr-3 text-emerald-300">{topic}</td>
                    <td className="py-1.5 pr-3">{info.hz} Hz</td>
                    <td className="py-1.5">{info.delay_ms !== undefined && info.delay_ms >= 0 ? `${info.delay_ms} ms` : '--'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
