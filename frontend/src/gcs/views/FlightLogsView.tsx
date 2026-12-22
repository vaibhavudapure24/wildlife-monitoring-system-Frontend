import { useQuery } from '@tanstack/react-query';
import { Download } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useAppStore } from '@/store/useAppStore';
import { gcsApi, resolveAuthorizedUrl } from '../api';
import type { GCSLogsResponse } from '../types';

export function FlightLogsView() {
  const { apiUrl, pushToast } = useAppStore();
  const logsQuery = useQuery<GCSLogsResponse>({
    queryKey: ['gcs-logs', apiUrl],
    queryFn: gcsApi.getLogs,
    refetchInterval: 6000,
    retry: 1,
  });

  async function handleExport(fmt: 'csv' | 'pdf') {
    try {
      const rep = await gcsApi.exportReport('daily', fmt);
      window.open(resolveAuthorizedUrl(`/report/${rep.id}/download`), '_blank', 'noopener');
      pushToast({ title: `Report exported (${fmt.toUpperCase()})`, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Export failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-lg font-bold">Flight Sessions &amp; Operator Command Audit</h2>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={() => void handleExport('csv')}>
            <Download className="h-3.5 w-3.5" /> CSV Report
          </Button>
          <Button size="sm" onClick={() => void handleExport('pdf')}>
            <Download className="h-3.5 w-3.5" /> PDF Report
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Flight Sessions</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {(logsQuery.data?.flights ?? []).map((f) => (
              <div key={f.id} className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 flex justify-between items-center">
                <div>
                  <div className="font-mono-tech font-bold">
                    {f.flight_uid} <Badge variant={f.mode === 'SIMULATION' ? 'simulated' : 'default'}>{f.mode}</Badge>
                  </div>
                  <div className="text-[11px] text-slate-400">{f.connection_uri}</div>
                </div>
                <div className="text-right font-mono-tech text-slate-400">
                  <div>{f.started_at ? new Date(f.started_at).toLocaleString() : 'N/A'}</div>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card className="border-slate-700/70 bg-slate-950/90">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Command Authorization &amp; ACK Log</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs max-h-[420px] overflow-y-auto">
            {(logsQuery.data?.commands ?? []).map((c) => (
              <div key={c.id} className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-mono-tech font-bold">
                    {c.command} <Badge variant={c.accepted ? 'default' : 'destructive'}>{c.accepted ? 'ACCEPTED' : 'BLOCKED'}</Badge>
                  </span>
                  <span className="text-[10px] text-slate-400">{c.execution_mode} | {c.operator}</span>
                </div>
                <div className="text-[11px] text-slate-300">{c.ack_message}</div>
              </div>
            ))}
            {(logsQuery.data?.commands ?? []).length === 0 && (
              <div className="py-6 text-center text-slate-500">No flight commands issued yet.</div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
