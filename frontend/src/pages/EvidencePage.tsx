import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  Camera,
  Download,
  ExternalLink,
  Film,
  MapPin,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
} from 'lucide-react';
import { apiFetch, resolveAssetUrl } from '@/lib/api';
import { EvidenceItem, EvidenceResponse } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState, NotAvailableState } from '@/components/shared/StatusHelpers';
import { formatTimeAgo } from '@/lib/utils';
import { useAppStore } from '@/store/useAppStore';

type FilterTab = 'all' | 'detection' | 'alert' | 'snapshot' | 'video';

export function EvidencePage() {
  const apiUrl = useAppStore((s) => s.apiUrl);
  const [tab, setTab] = useState<FilterTab>('all');
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState<EvidenceItem | null>(null);

  const query = useQuery<EvidenceResponse>({
    queryKey: ['evidence-vault', apiUrl, tab],
    queryFn: () => apiFetch<EvidenceResponse>(`/evidence?evidence_type=${tab}&limit=200`),
    retry: 1,
  });

  const evidenceList = query.data?.evidence ?? [];
  const summary = query.data?.summary ?? {
    total: 0,
    detections: 0,
    alerts: 0,
    snapshots: 0,
    videos: 0,
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return evidenceList;
    return evidenceList.filter((item) =>
      [
        item.evidence_id,
        item.title,
        item.species || '',
        item.camera_id || '',
        item.message || '',
        item.filename,
        item.severity || '',
      ]
        .join(' ')
        .toLowerCase()
        .includes(q)
    );
  }, [evidenceList, search]);

  function exportManifestCsv() {
    const header = ['evidence_id', 'source_type', 'media_type', 'title', 'species', 'confidence', 'severity', 'camera_id', 'url', 'timestamp'];
    const lines = [
      header.join(','),
      ...filtered.map((e) =>
        [
          e.evidence_id,
          e.source_type,
          e.media_type,
          `"${(e.title || '').replace(/"/g, '""')}"`,
          e.species ?? '',
          e.confidence ?? '',
          e.severity ?? '',
          e.camera_id ?? '',
          e.url ?? '',
          e.timestamp,
        ].join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const dlUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = dlUrl;
    a.download = `wildlife_evidence_${Date.now()}.csv`;
    a.click();
    URL.revokeObjectURL(dlUrl);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-emerald-400" /> Evidence Vault
          </h1>
          <p className="text-xs text-muted-foreground">
            Forensic detection frames, incident alert snapshots, camera captures, and uploaded footage with metadata
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="outline" onClick={() => query.refetch()} disabled={query.isFetching}>
            <RefreshCw className={`h-3.5 w-3.5 ${query.isFetching ? 'animate-spin' : ''}`} /> Refresh
          </Button>
          <Button size="sm" variant="outline" onClick={exportManifestCsv} disabled={filtered.length === 0}>
            <Download className="h-3.5 w-3.5" /> Export Manifest CSV
          </Button>
        </div>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription>Total Evidence Items</CardDescription>
            <CardTitle className="text-2xl font-mono-tech">{summary.total}</CardTitle>
          </CardHeader>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription>Annotated Detections</CardDescription>
            <CardTitle className="text-2xl font-mono-tech text-emerald-400">{summary.detections}</CardTitle>
          </CardHeader>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription>Alert Incidents</CardDescription>
            <CardTitle className="text-2xl font-mono-tech text-amber-400">{summary.alerts}</CardTitle>
          </CardHeader>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-2">
            <CardDescription>Snapshots &amp; Videos</CardDescription>
            <CardTitle className="text-2xl font-mono-tech text-cyan-400">{summary.snapshots + summary.videos}</CardTitle>
          </CardHeader>
        </Card>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5 text-xs">
          {(
            [
              ['all', 'All Evidence'],
              ['detection', 'Detection Frames'],
              ['alert', 'Alert Evidence'],
              ['snapshot', 'Snapshots'],
              ['video', 'Videos'],
            ] as const
          ).map(([val, label]) => (
            <button
              key={val}
              onClick={() => setTab(val)}
              className={`px-3 py-1.5 rounded-lg border transition ${
                tab === val ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-medium' : 'border-border hover:bg-secondary'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="relative">
          <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2.5" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ID, species, camera, alert..."
            className="pl-8 pr-3 py-1.5 rounded-lg border border-border bg-background text-xs w-64"
          />
        </div>
      </div>

      {query.isError && <ErrorState message={(query.error as Error).message} onRetry={() => query.refetch()} />}

      {query.isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton className="h-56" /><Skeleton className="h-56" /><Skeleton className="h-56" /><Skeleton className="h-56" />
        </div>
      ) : filtered.length === 0 ? (
        <NotAvailableState
          title="No matching evidence found"
          description="Run POST /detect, capture a live snapshot, upload a video, or trigger an alert to record verifiable evidence."
        />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {filtered.map((item) => {
            const assetUrl = item.url ? resolveAssetUrl(item.url) : '';
            return (
              <Card
                key={item.evidence_id}
                className="glass-card overflow-hidden cursor-pointer hover:border-emerald-500/50 transition flex flex-col"
                onClick={() => setSelected(item)}
              >
                <div className="aspect-video bg-black/80 flex items-center justify-center overflow-hidden relative">
                  {item.media_type === 'video' && assetUrl ? (
                    <div className="flex flex-col items-center text-muted-foreground text-xs">
                      <Film className="h-8 w-8 mb-1 text-emerald-400" />
                      <span>Video Evidence</span>
                    </div>
                  ) : item.media_type === 'image' && assetUrl ? (
                    <img src={assetUrl} alt={item.filename} className="w-full h-full object-cover" />
                  ) : (
                    <div className="flex flex-col items-center justify-center p-4 text-center text-xs text-muted-foreground">
                      <AlertTriangle className="h-7 w-7 mb-1.5 text-amber-400" />
                      <span className="line-clamp-3">{item.message || item.title}</span>
                    </div>
                  )}
                  <Badge className="absolute top-2 left-2 font-mono-tech text-[10px]" variant="secondary">
                    {item.evidence_id}
                  </Badge>
                  {item.severity && (
                    <Badge
                      className="absolute top-2 right-2 text-[10px] uppercase"
                      variant={item.severity === 'critical' ? 'destructive' : 'warning'}
                    >
                      {item.severity}
                    </Badge>
                  )}
                </div>

                <CardHeader className="p-3 space-y-1 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle className="text-xs truncate">{item.title}</CardTitle>
                    {item.confidence != null && (
                      <Badge variant="default" className="text-[10px] font-mono-tech">
                        {(item.confidence * 100).toFixed(1)}%
                      </Badge>
                    )}
                  </div>
                  <CardDescription className="text-[11px] flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1 truncate">
                      <Camera className="h-3 w-3 shrink-0" /> {item.camera_id || 'system'}
                    </span>
                    <span className="font-mono-tech shrink-0">{formatTimeAgo(item.timestamp)}</span>
                  </CardDescription>
                  {item.bbox && (
                    <p className="text-[10px] font-mono-tech text-muted-foreground">
                      BBox: [{item.bbox.map((v) => Math.round(v)).join(', ')}]
                    </p>
                  )}
                </CardHeader>
              </Card>
            );
          })}
        </div>
      )}

      {/* Lightbox Inspector Modal */}
      {selected && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setSelected(null)}
        >
          <Card className="max-w-3xl w-full overflow-hidden max-h-[90vh] flex flex-col" onClick={(e) => e.stopPropagation()}>
            <CardHeader className="flex-row items-center justify-between space-y-0 border-b border-border/60">
              <div>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Badge variant="secondary" className="font-mono-tech">{selected.evidence_id}</Badge>
                  <span>{selected.title}</span>
                </CardTitle>
                <CardDescription className="font-mono-tech text-xs mt-1">
                  {new Date(selected.timestamp).toLocaleString()} · Source: {selected.camera_id || 'system'}
                </CardDescription>
              </div>
              <button onClick={() => setSelected(null)} aria-label="Close evidence inspector">
                <X className="h-5 w-5" />
              </button>
            </CardHeader>

            <CardContent className="p-4 space-y-4 overflow-y-auto">
              {selected.url && selected.media_type === 'video' && (
                <video src={resolveAssetUrl(selected.url)} controls className="w-full max-h-[55vh] rounded-lg bg-black" />
              )}
              {selected.url && selected.media_type === 'image' && (
                <img
                  src={resolveAssetUrl(selected.url)}
                  alt={selected.filename}
                  className="w-full max-h-[55vh] object-contain rounded-lg bg-black border border-border"
                />
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs bg-secondary/40 rounded-lg p-3 border border-border/60">
                <div>
                  <span className="text-muted-foreground block">Filename / Record</span>
                  <span className="font-mono-tech break-all">{selected.filename}</span>
                </div>
                <div>
                  <span className="text-muted-foreground block">Type / Severity</span>
                  <span className="font-mono-tech uppercase">
                    {selected.source_type} {selected.severity ? `(${selected.severity})` : ''}
                  </span>
                </div>
                {selected.bbox && (
                  <div>
                    <span className="text-muted-foreground block">Bounding Box [x1, y1, x2, y2]</span>
                    <span className="font-mono-tech">[{selected.bbox.map((v) => v.toFixed(1)).join(', ')}]</span>
                  </div>
                )}
                {selected.gps_lat != null && selected.gps_lon != null && (
                  <div>
                    <span className="text-muted-foreground block">GPS Location</span>
                    <span className="font-mono-tech inline-flex items-center gap-1">
                      <MapPin className="h-3 w-3 text-emerald-400" />
                      {selected.gps_lat.toFixed(5)}, {selected.gps_lon.toFixed(5)}
                    </span>
                  </div>
                )}
                {selected.message && (
                  <div className="sm:col-span-2">
                    <span className="text-muted-foreground block">Incident Details</span>
                    <span>{selected.message}</span>
                  </div>
                )}
              </div>

              {selected.url && (
                <div className="flex justify-end gap-2">
                  <a
                    href={resolveAssetUrl(selected.url)}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-secondary"
                  >
                    <ExternalLink className="h-3.5 w-3.5" /> Open Original
                  </a>
                  <a
                    href={resolveAssetUrl(selected.url)}
                    download={selected.filename}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
                  >
                    <Download className="h-3.5 w-3.5" /> Download Evidence
                  </a>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
