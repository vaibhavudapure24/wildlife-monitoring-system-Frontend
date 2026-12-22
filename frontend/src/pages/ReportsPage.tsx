import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, Eye, FileText, X } from 'lucide-react';
import { apiFetch, getApiBaseUrl } from '@/lib/api';
import { ReportItem } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ErrorState } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';

interface ReportPreviewRes {
  id: number;
  report_type: string;
  report_format: string;
  summary: string;
  filename: string | null;
  rows: Array<Record<string, string>>;
  generated_at: string;
}

export function ReportsPage() {
  const { apiUrl, apiKey, pushToast } = useAppStore();
  const [reportType, setReportType] = useState<'daily' | 'weekly' | 'monthly'>('daily');
  const [reportFormat, setReportFormat] = useState<'pdf' | 'csv'>('pdf');
  const [generating, setGenerating] = useState(false);
  const [preview, setPreview] = useState<ReportPreviewRes | null>(null);

  const query = useQuery<ReportItem[]>({
    queryKey: ['reports', apiUrl],
    queryFn: () => apiFetch('/report'),
    retry: 1,
  });

  async function generateReport() {
    setGenerating(true);
    try {
      const res = await apiFetch<{ filename: string }>(
        `/report/generate?report_type=${reportType}&report_format=${reportFormat}`,
        { method: 'POST' }
      );
      await query.refetch();
      pushToast({ title: 'Report compiled', description: res.filename, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Report failed', description: (e as Error).message, variant: 'destructive' });
    } finally {
      setGenerating(false);
    }
  }

  async function openPreview(id: number) {
    try {
      const data = await apiFetch<ReportPreviewRes>(`/report/${id}/preview`);
      setPreview(data);
    } catch (e) {
      pushToast({ title: 'Preview failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <FileText className="h-5 w-5 text-emerald-400" /> Reports
          </h1>
          <p className="text-xs text-muted-foreground">
            Daily, weekly, and monthly PDF/CSV report generator with inline preview
          </p>
        </div>
        <Badge variant="warning">Experimental / Planned Verification</Badge>
      </div>

      {query.isError && <ErrorState message={(query.error as Error).message} onRetry={() => query.refetch()} />}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="glass-card">
          <CardHeader>
            <CardTitle>Generate Report</CardTitle>
            <CardDescription>Compile census, alerts, and health summaries</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div>
              <label className="text-muted-foreground block mb-1">Cadence</label>
              <select
                value={reportType}
                onChange={(e) => setReportType(e.target.value as 'daily' | 'weekly' | 'monthly')}
                className="w-full rounded-lg border border-border bg-background px-3 py-2"
              >
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
              </select>
            </div>

            <div>
              <label className="text-muted-foreground block mb-1">Format</label>
              <div className="flex gap-2">
                {(['pdf', 'csv'] as const).map((fmt) => (
                  <button
                    key={fmt}
                    onClick={() => setReportFormat(fmt)}
                    className={`flex-1 py-2 rounded-lg border uppercase font-mono-tech ${
                      reportFormat === fmt ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400' : 'border-border'
                    }`}
                  >
                    {fmt}
                  </button>
                ))}
              </div>
            </div>

            <Button onClick={generateReport} disabled={generating} className="w-full">
              {generating ? 'Compiling...' : `Compile ${reportType} ${reportFormat.toUpperCase()}`}
            </Button>
          </CardContent>
        </Card>

        <Card className="glass-card lg:col-span-2">
          <CardHeader>
            <CardTitle>Generated Reports ({query.data?.length ?? 0})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {(query.data?.length ?? 0) === 0 ? (
              <div className="text-xs text-muted-foreground py-8 text-center">No reports generated yet.</div>
            ) : (
              query.data?.map((r) => (
                <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/70 p-3 text-xs">
                  <div>
                    <div className="flex items-center gap-2">
                      <Badge>{r.report_type.toUpperCase()}</Badge>
                      <Badge variant="secondary">{r.report_format.toUpperCase()}</Badge>
                      <span className="font-mono-tech text-muted-foreground">
                        {new Date(r.generated_at).toLocaleString()}
                      </span>
                    </div>
                    <div className="text-muted-foreground mt-1">{r.summary}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button size="sm" variant="outline" onClick={() => openPreview(r.id)}>
                      <Eye className="h-3.5 w-3.5" /> Preview
                    </Button>
                    <a
                      href={`${getApiBaseUrl()}/report?report_id=${r.id}&download=true&api_key=${encodeURIComponent(apiKey)}`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
                    >
                      <Download className="h-3.5 w-3.5" /> Download
                    </a>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {preview && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4" onClick={() => setPreview(null)}>
          <Card className="max-w-2xl w-full max-h-[80vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <div>
                <CardTitle>Report Preview: {preview.filename || `#${preview.id}`}</CardTitle>
                <CardDescription>{preview.summary}</CardDescription>
              </div>
              <button onClick={() => setPreview(null)} aria-label="Close report preview"><X className="h-5 w-5" /></button>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {preview.rows.length > 0 ? (
                <table className="w-full text-left font-mono-tech">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-1.5 pr-3">Section</th>
                      <th className="py-1.5 pr-3">Key</th>
                      <th className="py-1.5 pr-3">Value</th>
                      <th className="py-1.5">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {preview.rows.map((row, idx) => (
                      <tr key={idx}>
                        <td className="py-1.5 pr-3">{row.Section}</td>
                        <td className="py-1.5 pr-3">{row.Key}</td>
                        <td className="py-1.5 pr-3">{row.Value}</td>
                        <td className="py-1.5">{row.Details}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div className="text-muted-foreground">
                  PDF binary generated. Use the Download button to view the full formatted PDF document.
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
