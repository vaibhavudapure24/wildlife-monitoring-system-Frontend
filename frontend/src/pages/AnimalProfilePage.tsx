import { useParams, Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, PawPrint } from 'lucide-react';
import { apiFetch, resolveAssetUrl } from '@/lib/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState, NotAvailableState } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';

interface AnimalProfileRes {
  animal: {
    id: number;
    track_uid: string;
    species: string;
    rfid_tag: string | null;
    estimated_age: string | null;
    estimated_sex: string | null;
    notes: string | null;
    first_seen: string;
    last_seen: string;
  };
  detections: Array<{ id: number; confidence: number; camera_id: string | null; timestamp: string }>;
  behaviors: Array<{ id: number; behavior: string; confidence: number; timestamp: string }>;
  health: { activity_level: number; stress_index: number; injury_risk_score: number; diagnostics: string | null } | null;
  snapshots: Array<{ id: number; file_path: string; caption: string | null; timestamp: string }>;
}

export function AnimalProfilePage() {
  const { id } = useParams();
  const apiUrl = useAppStore((s) => s.apiUrl);

  const query = useQuery<AnimalProfileRes>({
    queryKey: ['animal-profile', apiUrl, id],
    queryFn: () => apiFetch(`/animals/${id}`),
    enabled: Boolean(id),
    retry: 1,
  });

  if (query.isLoading) return <Skeleton className="h-64 w-full" />;
  if (query.isError) return <ErrorState message={(query.error as Error).message} onRetry={() => query.refetch()} />;

  const data = query.data;
  if (!data) return null;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Link to="/animals" className="p-2 rounded-lg border border-border hover:bg-secondary">
          <ArrowLeft className="h-4 w-4" />
        </Link>
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <PawPrint className="h-5 w-5 text-emerald-400" />
            {data.animal.species} · {data.animal.track_uid}
          </h1>
          <p className="text-xs text-muted-foreground font-mono-tech">
            RFID: {data.animal.rfid_tag || 'Unassigned'} · First seen: {new Date(data.animal.first_seen).toLocaleString()}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="glass-card">
          <CardHeader>
            <CardTitle>Detection History ({data.detections.length})</CardTitle>
            <CardDescription>Sightings linked to this animal record</CardDescription>
          </CardHeader>
          <CardContent>
            {data.detections.length === 0 ? (
              <div className="text-xs text-muted-foreground py-4">No detections linked yet.</div>
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
                {data.detections.map((d) => (
                  <div key={d.id} className="flex justify-between rounded-lg border border-border/60 px-3 py-2">
                    <span>Confidence {(d.confidence * 100).toFixed(1)}% · {d.camera_id || 'cam'}</span>
                    <span className="font-mono-tech text-muted-foreground">{new Date(d.timestamp).toLocaleString()}</span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader>
            <CardTitle>Behavior &amp; Health</CardTitle>
            <CardDescription>Behavior recognition &amp; anomaly metrics</CardDescription>
          </CardHeader>
          <CardContent>
            {data.behaviors.length === 0 && !data.health ? (
              <NotAvailableState
                title="Behavior & Health: Not available yet"
                description="Behavior recognition and continuous health metrics are not wired to live stream inference yet."
              />
            ) : (
              <div className="space-y-3 text-xs">
                {data.health && (
                  <div className="rounded-lg border border-border p-3 flex gap-4">
                    <div>Activity: <strong>{(data.health.activity_level * 100).toFixed(0)}%</strong></div>
                    <div>Stress: <strong>{(data.health.stress_index * 100).toFixed(0)}%</strong></div>
                    <div>Injury risk: <strong>{(data.health.injury_risk_score * 100).toFixed(0)}%</strong></div>
                  </div>
                )}
                {data.behaviors.map((b) => (
                  <div key={b.id} className="flex justify-between rounded-lg border border-border/60 px-3 py-2">
                    <Badge>{b.behavior}</Badge>
                    <span className="font-mono-tech text-muted-foreground">{(b.confidence * 100).toFixed(0)}%</span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="glass-card">
        <CardHeader>
          <CardTitle>Snapshot Gallery</CardTitle>
        </CardHeader>
        <CardContent>
          {data.snapshots.length === 0 ? (
            <div className="text-xs text-muted-foreground py-4">No snapshots associated with this animal yet.</div>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {data.snapshots.map((s) => (
                <img
                  key={s.id}
                  src={resolveAssetUrl(s.file_path)}
                  alt={s.caption || 'Animal snapshot'}
                  className="rounded-lg border border-border object-cover aspect-video"
                />
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
