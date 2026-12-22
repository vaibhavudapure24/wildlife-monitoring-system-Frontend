import { useQuery } from '@tanstack/react-query';
import { Cpu } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { SystemStatusResponse } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';

export function SystemStatusPage() {
  const apiUrl = useAppStore((s) => s.apiUrl);

  const query = useQuery<SystemStatusResponse>({
    queryKey: ['system-status', apiUrl],
    queryFn: () => apiFetch('/system/status'),
    refetchInterval: 10000,
    retry: 1,
  });

  const data = query.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold flex items-center gap-2">
          <Cpu className="h-5 w-5 text-emerald-400" /> System Status
        </h1>
        <p className="text-xs text-muted-foreground">
          Live diagnostics honestly distinguishing Implemented modules vs Planned modules
        </p>
      </div>

      {query.isError && <ErrorState message={(query.error as Error).message} onRetry={() => query.refetch()} />}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card className="glass-card">
          <CardHeader className="pb-1"><CardDescription>Database</CardDescription></CardHeader>
          <CardContent className="font-display text-lg font-bold">
            {data?.database_connected ? (
              <span className="text-emerald-400">Connected</span>
            ) : (
              <span className="text-amber-400">Degraded / Checking</span>
            )}
          </CardContent>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-1"><CardDescription>Compute Device</CardDescription></CardHeader>
          <CardContent className="font-display text-lg font-bold">{data?.compute_device ?? '—'}</CardContent>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-1"><CardDescription>BMS Source</CardDescription></CardHeader>
          <CardContent className="font-display text-lg font-bold capitalize">{data?.bms_source ?? '—'}</CardContent>
        </Card>
      </div>

      {query.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {(data?.modules ?? []).map((m) => (
            <Card key={m.id} className="glass-card">
              <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm">{m.name}</CardTitle>
                <Badge
                  variant={
                    m.status === 'implemented'
                      ? 'default'
                      : m.status === 'degraded'
                      ? 'destructive'
                      : 'warning'
                  }
                >
                  {m.status === 'implemented' ? 'Implemented' : m.status === 'degraded' ? 'Degraded' : 'Planned'}
                </Badge>
              </CardHeader>
              <CardContent>
                <p className="text-xs text-muted-foreground">{m.details}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
