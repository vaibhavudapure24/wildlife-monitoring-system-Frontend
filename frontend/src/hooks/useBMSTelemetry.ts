import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, getWsUrl } from '@/lib/api';
import { BMSHistoryPoint, BMSSnapshot } from '@/types/api';
import { useAppStore } from '@/store/useAppStore';

export function useBMSTelemetry() {
  const apiUrl = useAppStore((s) => s.apiUrl);
  const [liveSnapshot, setLiveSnapshot] = useState<BMSSnapshot | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const historyRef = useRef<BMSHistoryPoint[]>([]);

  const query = useQuery<BMSSnapshot>({
    queryKey: ['bms-telemetry', apiUrl],
    queryFn: () => apiFetch<BMSSnapshot>('/bms/telemetry'),
    refetchInterval: wsConnected ? false : 3000,
    retry: 1,
  });

  const historyQuery = useQuery<{ history: BMSHistoryPoint[] }>({
    queryKey: ['bms-history', apiUrl],
    queryFn: () => apiFetch<{ history: BMSHistoryPoint[] }>('/bms/history'),
    refetchInterval: 4000,
    retry: 1,
  });

  useEffect(() => {
    const wsUrl = getWsUrl('/ws/telemetry');
    if (!wsUrl) {
      setWsConnected(false);
      return;
    }
    let ws: WebSocket | null = null;
    let active = true;
    try {
      ws = new WebSocket(wsUrl);
      ws.onopen = () => {
        if (active) setWsConnected(true);
      };
      ws.onmessage = (evt) => {
        if (!active) return;
        try {
          const snap = JSON.parse(evt.data) as BMSSnapshot;
          setLiveSnapshot(snap);
          useAppStore.getState().setBackendOnline(true);
          if (snap.pack && snap.temperatures_c) {
            const temps = Object.values(snap.temperatures_c);
            historyRef.current = [
              ...historyRef.current.slice(-119),
              {
                timestamp: snap.timestamp,
                voltage_v: snap.pack.voltage_v,
                current_a: snap.pack.current_a,
                power_w: snap.pack.power_w,
                soc_pct: snap.pack.soc_pct,
                max_temp_c: temps.length ? Math.max(...temps) : 0,
                is_simulated: snap.is_simulated,
              },
            ];
          }
        } catch {
          // ignore malformed ws frame
        }
      };
      ws.onclose = () => {
        if (active) setWsConnected(false);
      };
      ws.onerror = () => {
        if (active) setWsConnected(false);
      };
    } catch {
      setWsConnected(false);
    }

    return () => {
      active = false;
      ws?.close();
    };
  }, [apiUrl]);

  const snapshot = liveSnapshot ?? query.data ?? null;
  const history =
    historyRef.current.length > (historyQuery.data?.history?.length ?? 0)
      ? historyRef.current
      : historyQuery.data?.history ?? [];

  return {
    snapshot,
    history,
    wsConnected,
    isLoading: query.isLoading && !snapshot,
    error: query.error,
    refetch: query.refetch,
  };
}
