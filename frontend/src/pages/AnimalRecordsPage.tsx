import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Download, PawPrint, Search } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { AnimalSummary } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState, NotAvailableState } from '@/components/shared/StatusHelpers';
import { formatTimeAgo } from '@/lib/utils';
import { useAppStore } from '@/store/useAppStore';

export function AnimalRecordsPage() {
  const apiUrl = useAppStore((s) => s.apiUrl);
  const [search, setSearch] = useState('');
  const [speciesFilter, setSpeciesFilter] = useState('all');

  const query = useQuery<{ count: number; animals: AnimalSummary[] }>({
    queryKey: ['animals', apiUrl],
    queryFn: () => apiFetch('/animals?limit=200'),
    retry: 1,
  });

  const animals = query.data?.animals ?? [];
  const speciesOptions = useMemo(() => Array.from(new Set(animals.map((a) => a.species))), [animals]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return animals.filter((a) => {
      if (speciesFilter !== 'all' && a.species !== speciesFilter) return false;
      if (!q) return true;
      return (
        a.track_uid.toLowerCase().includes(q) ||
        a.species.toLowerCase().includes(q) ||
        (a.rfid_tag || '').toLowerCase().includes(q)
      );
    });
  }, [animals, search, speciesFilter]);

  function exportCsv() {
    const header = ['id', 'track_uid', 'species', 'rfid_tag', 'detection_count', 'first_seen', 'last_seen'];
    const lines = [
      header.join(','),
      ...filtered.map((a) =>
        [a.id, a.track_uid, a.species, a.rfid_tag ?? '', a.detection_count, a.first_seen, a.last_seen].join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `wildlife_animals_${Date.now()}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <PawPrint className="h-5 w-5 text-emerald-400" /> Animal Records
          </h1>
          <p className="text-xs text-muted-foreground">
            Registered wildlife entities, RFID tags, and detection histories
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link to="/records">
            <Button size="sm" variant="outline">All Records →</Button>
          </Link>
          <Link to="/evidence">
            <Button size="sm" variant="outline">Evidence Vault →</Button>
          </Link>
          <Button size="sm" variant="outline" onClick={exportCsv} disabled={filtered.length === 0}>
            <Download className="h-3.5 w-3.5" /> Export CSV
          </Button>
        </div>
      </div>

      {query.isError && (
        <ErrorState message={(query.error as Error).message} onRetry={() => query.refetch()} />
      )}

      <Card className="glass-card">
        <CardHeader className="flex-col sm:flex-row sm:items-center sm:justify-between gap-3 space-y-0">
          <div>
            <CardTitle>Tracked Animals ({filtered.length})</CardTitle>
            <CardDescription>Click any animal ID to view full profile, snapshot gallery &amp; history</CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2.5" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search ID, species, RFID..."
                className="pl-8 pr-3 py-1.5 rounded-lg border border-border bg-background text-xs"
              />
            </div>
            <select
              value={speciesFilter}
              onChange={(e) => setSpeciesFilter(e.target.value)}
              className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs"
            >
              <option value="all">All Species</option>
              {speciesOptions.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
        </CardHeader>
        <CardContent>
          {query.isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : filtered.length === 0 ? (
            <NotAvailableState
              title="No animal records found"
              description="Persistent tracking IDs are not built into the live stream yet, or no animals have been logged in the database."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground font-mono-tech">
                  <tr>
                    <th className="py-2.5 pr-4">Track UID</th>
                    <th className="py-2.5 pr-4">Species</th>
                    <th className="py-2.5 pr-4">RFID</th>
                    <th className="py-2.5 pr-4">Detections</th>
                    <th className="py-2.5 pr-4">Health</th>
                    <th className="py-2.5 pr-4">Last Seen</th>
                    <th className="py-2.5">Profile</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {filtered.map((a) => (
                    <tr key={a.id} className="hover:bg-secondary/40">
                      <td className="py-2.5 pr-4 font-mono-tech font-medium">{a.track_uid}</td>
                      <td className="py-2.5 pr-4"><Badge>{a.species}</Badge></td>
                      <td className="py-2.5 pr-4 font-mono-tech text-muted-foreground">{a.rfid_tag || '—'}</td>
                      <td className="py-2.5 pr-4 font-mono-tech">{a.detection_count}</td>
                      <td className="py-2.5 pr-4 text-muted-foreground">
                        {a.latest_health ? `Stress ${(a.latest_health.stress_index * 100).toFixed(0)}%` : 'Not available yet'}
                      </td>
                      <td className="py-2.5 pr-4 text-muted-foreground">{formatTimeAgo(a.last_seen)}</td>
                      <td className="py-2.5">
                        <Link to={`/animals/${a.id}`} className="text-emerald-400 hover:underline font-medium">
                          View →
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
