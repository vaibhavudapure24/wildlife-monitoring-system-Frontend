import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Database,
  Download,
  RefreshCw,
  Search,
} from 'lucide-react';
import { apiFetch, resolveAssetUrl, resolveAuthorizedUrl } from '@/lib/api';
import { AnimalSummary, RecordsOverviewResponse, ReportItem } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState, NotAvailableState } from '@/components/shared/StatusHelpers';
import { formatTimeAgo } from '@/lib/utils';
import { useAppStore } from '@/store/useAppStore';

type RecordTab =
  | 'detections'
  | 'animals'
  | 'behavior'
  | 'health'
  | 'anomalies'
  | 'alerts'
  | 'battery'
  | 'jobs';

interface HistoryEnvelope {
  category: string;
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  items: Array<Record<string, any>>;
}

export function AllRecordsPage() {
  const apiUrl = useAppStore((s) => s.apiUrl);
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<RecordTab>('detections');
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');

  const summaryQuery = useQuery<RecordsOverviewResponse>({
    queryKey: ['records-overview', apiUrl],
    queryFn: () => apiFetch<RecordsOverviewResponse>('/records?limit=100'),
    retry: 1,
  });

  const historyQuery = useQuery<HistoryEnvelope>({
    queryKey: ['records-tab', apiUrl, tab, page],
    queryFn: () => apiFetch<HistoryEnvelope>(`/history?category=${tab}&page=${page}&page_size=25`),
    enabled: tab !== 'animals',
    retry: 1,
  });

  const animalsQuery = useQuery<{ total: number; animals: AnimalSummary[] }>({
    queryKey: ['records-animals', apiUrl, page],
    queryFn: () => apiFetch(`/animals?page=${page}&page_size=50`),
    enabled: tab === 'animals',
    retry: 1,
  });

  const reportsQuery = useQuery<{ reports: ReportItem[] }>({
    queryKey: ['records-reports', apiUrl],
    queryFn: () => apiFetch('/report'),
    enabled: tab === 'jobs',
    retry: 1,
  });

  const ackMutation = useMutation({
    mutationFn: (id: number) => apiFetch(`/alerts/${id}/ack`, { method: 'POST' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['records-tab', apiUrl, 'alerts'] });
      queryClient.invalidateQueries({ queryKey: ['records-overview', apiUrl] });
    },
  });

  const counts = summaryQuery.data?.counts;
  const rawRows: Array<Record<string, any>> =
    tab === 'animals' ? animalsQuery.data?.animals ?? [] : historyQuery.data?.items ?? [];

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rawRows;
    return rawRows.filter((row) => JSON.stringify(row).toLowerCase().includes(q));
  }, [rawRows, search]);

  const activeQuery = tab === 'animals' ? animalsQuery : historyQuery;
  const totalPages = tab === 'animals' ? 1 : historyQuery.data?.total_pages ?? 1;

  function switchTab(next: RecordTab) {
    setTab(next);
    setPage(1);
    setSearch('');
  }

  function exportCurrentCsv() {
    if (filteredRows.length === 0) return;
    const keys = Array.from(new Set(filteredRows.flatMap((r) => Object.keys(r))));
    const lines = [
      keys.join(','),
      ...filteredRows.map((row) =>
        keys
          .map((k) => {
            const v = row[k];
            const str = v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v);
            return `"${str.replace(/"/g, '""')}"`;
          })
          .join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `wildlife_${tab}_records_${Date.now()}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  const tabs: Array<{ id: RecordTab; label: string; count?: number }> = [
    { id: 'detections', label: 'Detections', count: counts?.detections },
    { id: 'animals', label: 'Animals', count: counts?.animals },
    { id: 'behavior', label: 'Behaviors', count: counts?.behaviors },
    { id: 'health', label: 'Health', count: counts?.health_records },
    { id: 'anomalies', label: 'Anomalies', count: counts?.anomalies },
    { id: 'alerts', label: 'Alerts', count: counts?.alerts },
    { id: 'battery', label: 'BMS Telemetry', count: counts?.battery_telemetry },
    { id: 'jobs', label: 'Jobs & Reports', count: (counts?.jobs ?? 0) + (counts?.reports ?? 0) },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <Database className="h-5 w-5 text-emerald-400" /> All Records
          </h1>
          <p className="text-xs text-muted-foreground">
            Unified explorer across every PostgreSQL record table (detections, animals, behaviors, health, anomalies, alerts, BMS &amp; jobs)
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              summaryQuery.refetch();
              activeQuery.refetch();
            }}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${activeQuery.isFetching ? 'animate-spin' : ''}`} /> Refresh
          </Button>
          <Button size="sm" variant="outline" onClick={exportCurrentCsv} disabled={filteredRows.length === 0}>
            <Download className="h-3.5 w-3.5" /> Export CSV
          </Button>
        </div>
      </div>

      {/* Database Count Ribbon */}
      {counts && (
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <Card className="glass-card">
            <CardHeader className="py-3 px-4">
              <CardDescription>Detections</CardDescription>
              <CardTitle className="text-xl font-mono-tech">{counts.detections}</CardTitle>
            </CardHeader>
          </Card>
          <Card className="glass-card">
            <CardHeader className="py-3 px-4">
              <CardDescription>Tracked Animals</CardDescription>
              <CardTitle className="text-xl font-mono-tech text-emerald-400">{counts.animals}</CardTitle>
            </CardHeader>
          </Card>
          <Card className="glass-card">
            <CardHeader className="py-3 px-4">
              <CardDescription>Alerts &amp; Anomalies</CardDescription>
              <CardTitle className="text-xl font-mono-tech text-amber-400">{counts.alerts + counts.anomalies}</CardTitle>
            </CardHeader>
          </Card>
          <Card className="glass-card">
            <CardHeader className="py-3 px-4">
              <CardDescription>Behaviors &amp; Health</CardDescription>
              <CardTitle className="text-xl font-mono-tech text-cyan-400">{counts.behaviors + counts.health_records}</CardTitle>
            </CardHeader>
          </Card>
          <Card className="glass-card">
            <CardHeader className="py-3 px-4">
              <CardDescription>BMS Logs</CardDescription>
              <CardTitle className="text-xl font-mono-tech text-violet-400">{counts.battery_telemetry}</CardTitle>
            </CardHeader>
          </Card>
        </div>
      )}

      {/* Tabs + Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5 text-xs">
          {tabs.map((t) => (
            <button
              key={t.id}
              onClick={() => switchTab(t.id)}
              className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1.5 transition ${
                tab === t.id
                  ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-medium'
                  : 'border-border hover:bg-secondary'
              }`}
            >
              <span>{t.label}</span>
              {t.count != null && (
                <span className="font-mono-tech text-[10px] opacity-75">({t.count})</span>
              )}
            </button>
          ))}
        </div>

        <div className="relative">
          <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2.5" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={`Search ${tab}...`}
            className="pl-8 pr-3 py-1.5 rounded-lg border border-border bg-background text-xs w-60"
          />
        </div>
      </div>

      {activeQuery.isError && (
        <ErrorState message={(activeQuery.error as Error).message} onRetry={() => activeQuery.refetch()} />
      )}

      <Card className="glass-card">
        <CardContent className="p-4">
          {activeQuery.isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : filteredRows.length === 0 ? (
            <NotAvailableState
              title={`No ${tab} records found`}
              description="Records appear automatically as detections, tracking events, alerts, and BMS packets are stored in PostgreSQL."
            />
          ) : (
            <div className="overflow-x-auto">
              {tab === 'detections' && (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground font-mono-tech">
                    <tr>
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">Species / Class</th>
                      <th className="py-2 pr-3">Confidence</th>
                      <th className="py-2 pr-3">Camera</th>
                      <th className="py-2 pr-3">BBox [x1,y1,x2,y2]</th>
                      <th className="py-2 pr-3">Evidence</th>
                      <th className="py-2">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredRows.map((d) => (
                      <tr key={d.id} className="hover:bg-secondary/40">
                        <td className="py-2 pr-3 font-mono-tech">#{d.id}</td>
                        <td className="py-2 pr-3"><Badge>{d.species}</Badge></td>
                        <td className="py-2 pr-3 font-mono-tech">{(d.confidence * 100).toFixed(1)}%</td>
                        <td className="py-2 pr-3 font-mono-tech text-muted-foreground">{d.camera_id || '—'}</td>
                        <td className="py-2 pr-3 font-mono-tech text-[11px] text-muted-foreground">
                          {Array.isArray(d.bbox) ? `[${d.bbox.map((v: number) => Math.round(v)).join(', ')}]` : '—'}
                        </td>
                        <td className="py-2 pr-3">
                          {d.image_path ? (
                            <a
                              href={resolveAssetUrl(`/${String(d.image_path).replace(/^\/+/, '')}`)}
                              target="_blank"
                              rel="noreferrer"
                              className="text-emerald-400 hover:underline"
                            >
                              View Frame
                            </a>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </td>
                        <td className="py-2 font-mono-tech text-muted-foreground">{formatTimeAgo(d.timestamp)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === 'animals' && (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground font-mono-tech">
                    <tr>
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">Track UID</th>
                      <th className="py-2 pr-3">Species</th>
                      <th className="py-2 pr-3">RFID</th>
                      <th className="py-2 pr-3">Detections</th>
                      <th className="py-2 pr-3">Last Seen</th>
                      <th className="py-2">Profile</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredRows.map((a) => (
                      <tr key={a.id} className="hover:bg-secondary/40">
                        <td className="py-2 pr-3 font-mono-tech">#{a.id}</td>
                        <td className="py-2 pr-3 font-mono-tech font-medium">{a.track_uid}</td>
                        <td className="py-2 pr-3"><Badge>{a.species}</Badge></td>
                        <td className="py-2 pr-3 font-mono-tech text-muted-foreground">{a.rfid_tag || '—'}</td>
                        <td className="py-2 pr-3 font-mono-tech">{a.detection_count ?? 0}</td>
                        <td className="py-2 pr-3 text-muted-foreground">{formatTimeAgo(a.last_seen)}</td>
                        <td className="py-2">
                          <Link to={`/animals/${a.id}`} className="text-emerald-400 hover:underline">
                            Open →
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === 'behavior' && (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground font-mono-tech">
                    <tr>
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">Animal</th>
                      <th className="py-2 pr-3">Behavior</th>
                      <th className="py-2 pr-3">Confidence</th>
                      <th className="py-2 pr-3">Duration</th>
                      <th className="py-2 pr-3">Camera</th>
                      <th className="py-2">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredRows.map((b) => (
                      <tr key={b.id} className="hover:bg-secondary/40">
                        <td className="py-2 pr-3 font-mono-tech">#{b.id}</td>
                        <td className="py-2 pr-3 font-mono-tech">#{b.animal_id}</td>
                        <td className="py-2 pr-3"><Badge variant="secondary">{b.behavior}</Badge></td>
                        <td className="py-2 pr-3 font-mono-tech">{(b.confidence * 100).toFixed(1)}%</td>
                        <td className="py-2 pr-3 font-mono-tech">{Number(b.duration_seconds || 0).toFixed(1)}s</td>
                        <td className="py-2 pr-3 font-mono-tech text-muted-foreground">{b.camera_id || '—'}</td>
                        <td className="py-2 text-muted-foreground">{formatTimeAgo(b.timestamp)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === 'health' && (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground font-mono-tech">
                    <tr>
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">Animal</th>
                      <th className="py-2 pr-3">Activity</th>
                      <th className="py-2 pr-3">Stress Index</th>
                      <th className="py-2 pr-3">Injury Risk</th>
                      <th className="py-2 pr-3">Movement (m)</th>
                      <th className="py-2">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredRows.map((h) => (
                      <tr key={h.id} className="hover:bg-secondary/40">
                        <td className="py-2 pr-3 font-mono-tech">#{h.id}</td>
                        <td className="py-2 pr-3 font-mono-tech">#{h.animal_id}</td>
                        <td className="py-2 pr-3 font-mono-tech">{(h.activity_level * 100).toFixed(0)}%</td>
                        <td className="py-2 pr-3 font-mono-tech">{(h.stress_index * 100).toFixed(0)}%</td>
                        <td className="py-2 pr-3 font-mono-tech">{(h.injury_risk_score * 100).toFixed(0)}%</td>
                        <td className="py-2 pr-3 font-mono-tech">{Number(h.daily_movement_m || 0).toFixed(1)} m</td>
                        <td className="py-2 text-muted-foreground">{formatTimeAgo(h.timestamp)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === 'anomalies' && (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground font-mono-tech">
                    <tr>
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">Type</th>
                      <th className="py-2 pr-3">Score</th>
                      <th className="py-2 pr-3">Severity</th>
                      <th className="py-2 pr-3">Camera</th>
                      <th className="py-2 pr-3">Details</th>
                      <th className="py-2">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredRows.map((an) => (
                      <tr key={an.id} className="hover:bg-secondary/40">
                        <td className="py-2 pr-3 font-mono-tech">#{an.id}</td>
                        <td className="py-2 pr-3 font-mono-tech">{an.anomaly_type}</td>
                        <td className="py-2 pr-3 font-mono-tech">{Number(an.anomaly_score).toFixed(3)}</td>
                        <td className="py-2 pr-3"><Badge variant="warning">{an.severity}</Badge></td>
                        <td className="py-2 pr-3 font-mono-tech text-muted-foreground">{an.camera_id || '—'}</td>
                        <td className="py-2 pr-3 max-w-xs truncate">{an.details || '—'}</td>
                        <td className="py-2 text-muted-foreground">{formatTimeAgo(an.timestamp)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === 'alerts' && (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground font-mono-tech">
                    <tr>
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">Type</th>
                      <th className="py-2 pr-3">Severity</th>
                      <th className="py-2 pr-3">Message</th>
                      <th className="py-2 pr-3">Source</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredRows.map((al) => (
                      <tr key={al.id} className="hover:bg-secondary/40">
                        <td className="py-2 pr-3 font-mono-tech">#{al.id}</td>
                        <td className="py-2 pr-3 font-mono-tech">{al.alert_type}</td>
                        <td className="py-2 pr-3">
                          <Badge variant={al.severity === 'critical' ? 'destructive' : 'warning'}>
                            {al.severity}
                          </Badge>
                        </td>
                        <td className="py-2 pr-3 max-w-md truncate">{al.message}</td>
                        <td className="py-2 pr-3 font-mono-tech text-muted-foreground">{al.camera_id || al.zone_name || '—'}</td>
                        <td className="py-2 pr-3">
                          {al.acknowledged ? (
                            <span className="inline-flex items-center gap-1 text-emerald-400">
                              <CheckCircle2 className="h-3.5 w-3.5" /> Acked
                            </span>
                          ) : (
                            <Button
                              size="sm"
                              variant="outline"
                              className="h-6 px-2 text-[11px]"
                              onClick={() => ackMutation.mutate(al.id)}
                            >
                              Acknowledge
                            </Button>
                          )}
                        </td>
                        <td className="py-2 text-muted-foreground">{formatTimeAgo(al.timestamp)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === 'battery' && (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground font-mono-tech">
                    <tr>
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">Device</th>
                      <th className="py-2 pr-3">Pack (V)</th>
                      <th className="py-2 pr-3">Cells [1..4]</th>
                      <th className="py-2 pr-3">Current / Power</th>
                      <th className="py-2 pr-3">Temp</th>
                      <th className="py-2 pr-3">SoC / SoH</th>
                      <th className="py-2 pr-3">Source</th>
                      <th className="py-2">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredRows.map((b) => (
                      <tr key={b.id} className="hover:bg-secondary/40">
                        <td className="py-2 pr-3 font-mono-tech">#{b.id}</td>
                        <td className="py-2 pr-3 font-mono-tech">{b.device_id}</td>
                        <td className="py-2 pr-3 font-mono-tech">{Number(b.pack_v).toFixed(2)} V</td>
                        <td className="py-2 pr-3 font-mono-tech text-[11px] text-muted-foreground">
                          {Array.isArray(b.cells_v) ? b.cells_v.map((v: number) => v.toFixed(2)).join(' / ') : '—'}
                        </td>
                        <td className="py-2 pr-3 font-mono-tech">
                          {Number(b.current_a).toFixed(1)}A / {Number(b.power_w).toFixed(0)}W
                        </td>
                        <td className="py-2 pr-3 font-mono-tech">{Number(b.max_temp_c).toFixed(1)}°C</td>
                        <td className="py-2 pr-3 font-mono-tech">
                          {Number(b.soc).toFixed(1)}% / {Number(b.soh).toFixed(0)}%
                        </td>
                        <td className="py-2 pr-3">
                          <Badge variant={b.simulated ? 'simulated' : 'default'}>
                            {b.simulated ? 'SIMULATED' : 'HARDWARE'}
                          </Badge>
                        </td>
                        <td className="py-2 text-muted-foreground">{formatTimeAgo(b.timestamp)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === 'jobs' && (
                <div className="space-y-6">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border text-muted-foreground font-mono-tech">
                      <tr>
                        <th className="py-2 pr-3">Job ID</th>
                        <th className="py-2 pr-3">Type</th>
                        <th className="py-2 pr-3">File</th>
                        <th className="py-2 pr-3">Status</th>
                        <th className="py-2 pr-3">Progress</th>
                        <th className="py-2">Created</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {filteredRows.map((j) => (
                        <tr key={j.id} className="hover:bg-secondary/40">
                          <td className="py-2 pr-3 font-mono-tech">{String(j.id).slice(0, 12)}…</td>
                          <td className="py-2 pr-3">{j.job_type}</td>
                          <td className="py-2 pr-3 font-mono-tech">{j.filename || '—'}</td>
                          <td className="py-2 pr-3">
                            <Badge variant={j.status === 'completed' ? 'default' : j.status === 'failed' ? 'destructive' : 'warning'}>
                              {j.status}
                            </Badge>
                          </td>
                          <td className="py-2 pr-3 font-mono-tech">{Number(j.progress_pct || 0).toFixed(0)}%</td>
                          <td className="py-2 text-muted-foreground">{formatTimeAgo(j.timestamp)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>

                  {(reportsQuery.data?.reports?.length ?? 0) > 0 && (
                    <div>
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                        Generated Reports ({reportsQuery.data?.reports?.length})
                      </h3>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
                        {reportsQuery.data?.reports.map((rep) => (
                          <div key={rep.id} className="flex items-center justify-between rounded-lg border border-border/60 px-3 py-2">
                            <div>
                              <span className="font-medium uppercase">{rep.report_type} ({rep.report_format})</span>
                              <span className="text-muted-foreground block text-[11px]">{new Date(rep.generated_at).toLocaleString()}</span>
                            </div>
                            <a
                              href={resolveAuthorizedUrl(`/report/${rep.id}/download`)}
                              target="_blank"
                              rel="noreferrer"
                              className="text-emerald-400 hover:underline inline-flex items-center gap-1"
                            >
                              <Download className="h-3.5 w-3.5" /> Download
                            </a>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Pagination */}
          {totalPages > 1 && (
            <div className="flex items-center justify-between pt-4 border-t border-border/60 mt-4 text-xs">
              <span className="text-muted-foreground font-mono-tech">
                Page {page} of {totalPages}
              </span>
              <div className="flex items-center gap-2">
                <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                  <ChevronLeft className="h-3.5 w-3.5" /> Prev
                </Button>
                <Button size="sm" variant="outline" disabled={page >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))}>
                  Next <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
