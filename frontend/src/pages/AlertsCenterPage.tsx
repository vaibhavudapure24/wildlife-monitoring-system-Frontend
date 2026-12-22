import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Bell, CheckCircle2, Mail, MessageSquare, Send } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { AlertRecord } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ErrorState } from '@/components/shared/StatusHelpers';
import { formatTimeAgo } from '@/lib/utils';
import { useAppStore } from '@/store/useAppStore';
import { WildlifeProtectionPanel } from '@/components/threats/WildlifeProtectionPanel';

interface ChannelsRes {
  channels: {
    email: { enabled: boolean; smtp_host: string; smtp_port: number; status: string };
    telegram: { enabled: boolean; chat_id: string; status: string };
    sms: { enabled: boolean; status: string };
  };
  rules: {
    cooldown_seconds: number;
    confidence_min: number;
    geofence_breach_severity: string;
    battery_rth_pct: number;
  };
}

export function AlertsCenterPage() {
  const { apiUrl, pushToast } = useAppStore();
  const [severityFilter, setSeverityFilter] = useState('all');
  const [unackOnly, setUnackOnly] = useState(false);

  const alertsQuery = useQuery<{ count: number; alerts: AlertRecord[] }>({
    queryKey: ['alerts-center', apiUrl, severityFilter, unackOnly],
    queryFn: () => {
      const params = new URLSearchParams();
      if (severityFilter !== 'all') params.set('severity', severityFilter);
      if (unackOnly) params.set('unacknowledged_only', 'true');
      return apiFetch(`/alerts?${params.toString()}`);
    },
    refetchInterval: 8000,
    retry: 1,
  });

  const channelsQuery = useQuery<ChannelsRes>({
    queryKey: ['alerts-channels', apiUrl],
    queryFn: () => apiFetch('/alerts/channels'),
    retry: 1,
  });

  async function acknowledge(id: number) {
    try {
      await apiFetch(`/alerts/${id}/acknowledge`, { method: 'POST' });
      await alertsQuery.refetch();
      pushToast({ title: `Alert #${id} acknowledged`, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Acknowledge failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <Bell className="h-5 w-5 text-amber-400" /> Alerts Center
          </h1>
          <p className="text-xs text-muted-foreground">
            Filter, acknowledge, and configure notification channels
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="rounded-lg border border-border bg-background px-2.5 py-1.5"
          >
            <option value="all">All Severities</option>
            <option value="critical">Critical</option>
            <option value="warning">Warning</option>
            <option value="info">Info</option>
          </select>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" checked={unackOnly} onChange={(e) => setUnackOnly(e.target.checked)} className="accent-emerald-500" />
            Unacknowledged only
          </label>
        </div>
      </div>

      {alertsQuery.isError && <ErrorState message={(alertsQuery.error as Error).message} onRetry={() => alertsQuery.refetch()} />}

      <WildlifeProtectionPanel />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="glass-card lg:col-span-2">
          <CardHeader>
            <CardTitle>Operational Alerts ({alertsQuery.data?.alerts.length ?? 0})</CardTitle>
          </CardHeader>
          <CardContent>
            {(alertsQuery.data?.alerts.length ?? 0) === 0 ? (
              <div className="text-xs text-muted-foreground py-8 text-center">
                No alerts matching your filters.
              </div>
            ) : (
              <div className="space-y-2.5">
                {alertsQuery.data?.alerts.map((a) => (
                  <div key={a.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border/70 p-3 text-xs">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <Badge variant={a.severity === 'critical' ? 'destructive' : a.severity === 'warning' ? 'warning' : 'secondary'}>
                          {a.severity}
                        </Badge>
                        <span className="font-mono-tech text-muted-foreground">{a.alert_type}</span>
                        <span className="text-muted-foreground">{formatTimeAgo(a.timestamp)}</span>
                      </div>
                      <div className="font-medium">{a.message}</div>
                    </div>
                    {a.acknowledged ? (
                      <Badge variant="default"><CheckCircle2 className="h-3 w-3" /> Acknowledged</Badge>
                    ) : (
                      <Button size="sm" variant="outline" onClick={() => acknowledge(a.id)}>
                        Acknowledge
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Channels & Rules */}
        <div className="space-y-4">
          <Card className="glass-card">
            <CardHeader>
              <CardTitle>Notification Channels</CardTitle>
              <CardDescription>External dispatchers (Planned / Credential Setup)</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <div className="flex items-center gap-2"><Mail className="h-4 w-4 text-sky-400" /> Email (SMTP)</div>
                <Badge variant="warning">Not available yet</Badge>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <div className="flex items-center gap-2"><Send className="h-4 w-4 text-sky-400" /> Telegram Bot</div>
                <Badge variant="warning">Not available yet</Badge>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <div className="flex items-center gap-2"><MessageSquare className="h-4 w-4 text-sky-400" /> Twilio SMS</div>
                <Badge variant="warning">Not available yet</Badge>
              </div>
              <Button size="sm" variant="outline" className="w-full" disabled title="Coming soon — configure SMTP/Telegram/Twilio credentials on backend">
                Send Test Notification (Coming soon)
              </Button>
            </CardContent>
          </Card>

          <Card className="glass-card">
            <CardHeader>
              <CardTitle>Rule Thresholds</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs font-mono-tech">
              <div className="flex justify-between"><span>Cooldown:</span><span>{channelsQuery.data?.rules.cooldown_seconds ?? 300}s</span></div>
              <div className="flex justify-between"><span>Min Confidence:</span><span>{channelsQuery.data?.rules.confidence_min ?? 0.45}</span></div>
              <div className="flex justify-between"><span>Battery RTH Warn:</span><span>{channelsQuery.data?.rules.battery_rth_pct ?? 22}%</span></div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
