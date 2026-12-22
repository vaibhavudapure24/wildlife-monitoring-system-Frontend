import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useAppStore } from '@/store/useAppStore';
import { gcsApi, getWsUrl } from '../api';
import type { GCSStateSnapshot } from '../types';
import { useAudioAlert } from './useAudioAlert';

export function useGCSTelemetry() {
  const apiUrl = useAppStore((s) => s.apiUrl);
  const [liveState, setLiveState] = useState<GCSStateSnapshot | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const { playTone } = useAudioAlert();

  const query = useQuery<GCSStateSnapshot>({
    queryKey: ['gcs-state', apiUrl],
    queryFn: gcsApi.getState,
    refetchInterval: wsConnected ? false : 2500,
    retry: 1,
  });

  useEffect(() => {
    const wsUrl = getWsUrl('/ws/gcs');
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
          const payload = JSON.parse(evt.data) as GCSStateSnapshot;
          setLiveState(payload);
          const crit = payload.alerts?.find((a) => a.audible && a.severity === 'critical');
          const warn = payload.alerts?.find((a) => a.audible && a.severity === 'warning');
          if (crit) playTone('critical');
          else if (warn) playTone('warning');
        } catch {
          // ignore malformed frames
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
  }, [apiUrl, playTone]);

  return {
    state: liveState ?? query.data ?? null,
    wsConnected,
    isLoading: query.isLoading && !liveState,
    error: query.error,
    refetch: query.refetch,
  };
}
