import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { BarChart3 } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { ErrorState, NotAvailableState } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';

interface AnalyticsRes {
  total_detections: number;
  species_distribution: Array<{ species: string; count: number }>;
  hourly_activity: Array<{ hour: number; count: number }>;
  detections_over_time: Array<{ date: string; count: number }>;
  confidence_distribution: Array<{ range: string; count: number }>;
  comparison: { period_a_count: number; period_b_count: number } | null;
}

const COLORS = ['#10b981', '#06b6d4', '#f59e0b', '#8b5cf6', '#ec4899', '#38bdf8'];

export function AnalyticsPage() {
  const apiUrl = useAppStore((s) => s.apiUrl);
  const [startA, setStartA] = useState('');
  const [endA, setEndA] = useState('');
  const [startB, setStartB] = useState('');
  const [endB, setEndB] = useState('');
  const [compareTrigger, setCompareTrigger] = useState(0);

  const query = useQuery<AnalyticsRes>({
    queryKey: ['analytics', apiUrl, compareTrigger],
    queryFn: () => {
      const params = new URLSearchParams();
      if (startA && endA && startB && endB) {
        params.set('start_a', startA);
        params.set('end_a', endA);
        params.set('start_b', startB);
        params.set('end_b', endB);
      }
      const qs = params.toString();
      return apiFetch<AnalyticsRes>(`/analytics${qs ? `?${qs}` : ''}`);
    },
    retry: 1,
  });

  const data = query.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold flex items-center gap-2">
          <BarChart3 className="h-5 w-5 text-emerald-400" /> Analytics
        </h1>
        <p className="text-xs text-muted-foreground">
          Species distribution, 24h activity heatmap, confidence distribution, and date-range comparison
        </p>
      </div>

      {query.isError && <ErrorState message={(query.error as Error).message} onRetry={() => query.refetch()} />}

      {/* Date Range Compare */}
      <Card className="glass-card">
        <CardHeader>
          <CardTitle>Date-Range Comparison</CardTitle>
          <CardDescription>Compare total detections across two calendar ranges</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-end gap-3 text-xs">
          <div>
            <label className="text-muted-foreground block mb-1">Period A Start</label>
            <input type="date" value={startA} onChange={(e) => setStartA(e.target.value)} className="rounded-lg border border-border bg-background px-2.5 py-1.5" />
          </div>
          <div>
            <label className="text-muted-foreground block mb-1">Period A End</label>
            <input type="date" value={endA} onChange={(e) => setEndA(e.target.value)} className="rounded-lg border border-border bg-background px-2.5 py-1.5" />
          </div>
          <div>
            <label className="text-muted-foreground block mb-1">Period B Start</label>
            <input type="date" value={startB} onChange={(e) => setStartB(e.target.value)} className="rounded-lg border border-border bg-background px-2.5 py-1.5" />
          </div>
          <div>
            <label className="text-muted-foreground block mb-1">Period B End</label>
            <input type="date" value={endB} onChange={(e) => setEndB(e.target.value)} className="rounded-lg border border-border bg-background px-2.5 py-1.5" />
          </div>
          <Button size="sm" onClick={() => setCompareTrigger((c) => c + 1)}>Compare</Button>
          {data?.comparison && (
            <div className="ml-auto font-mono-tech text-xs">
              Period A: <strong className="text-emerald-400">{data.comparison.period_a_count}</strong> · Period B:{' '}
              <strong className="text-sky-400">{data.comparison.period_b_count}</strong>
            </div>
          )}
        </CardContent>
      </Card>

      {data && data.total_detections === 0 ? (
        <NotAvailableState
          title="No detection analytics data yet"
          description="Run YOLO detection in Live Monitoring to populate real species, hourly activity, and confidence charts."
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <Card className="glass-card">
            <CardHeader><CardTitle>Species Distribution</CardTitle></CardHeader>
            <CardContent className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={data?.species_distribution ?? []} dataKey="count" nameKey="species" innerRadius={50} outerRadius={85}>
                    {(data?.species_distribution ?? []).map((_, idx) => (
                      <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          <Card className="glass-card">
            <CardHeader><CardTitle>Detections Over Time</CardTitle></CardHeader>
            <CardContent className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data?.detections_over_time ?? []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                  <XAxis dataKey="date" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 10 }} />
                  <Tooltip />
                  <Line type="monotone" dataKey="count" stroke="#10b981" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          <Card className="glass-card">
            <CardHeader><CardTitle>Hourly Activity Heatmap (24h UTC)</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-6 sm:grid-cols-12 gap-2">
              {(data?.hourly_activity ?? []).map((cell) => {
                const max = Math.max(1, ...(data?.hourly_activity ?? []).map((h) => h.count));
                const intensity = cell.count / max;
                return (
                  <div
                    key={cell.hour}
                    className="rounded-lg border border-border/60 p-2 text-center"
                    style={{ backgroundColor: `rgba(16, 185, 129, ${0.08 + intensity * 0.65})` }}
                    title={`${cell.hour}:00 — ${cell.count} detections`}
                  >
                    <div className="text-[10px] font-mono-tech text-muted-foreground">{String(cell.hour).padStart(2, '0')}h</div>
                    <div className="text-xs font-bold">{cell.count}</div>
                  </div>
                );
              })}
            </CardContent>
          </Card>

          <Card className="glass-card">
            <CardHeader><CardTitle>Confidence Distribution</CardTitle></CardHeader>
            <CardContent className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data?.confidence_distribution ?? []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                  <XAxis dataKey="range" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 10 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#06b6d4" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
