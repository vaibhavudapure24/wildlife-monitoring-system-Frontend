import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Camera, CircleDot, Maximize2, Square, Upload, Video } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { apiFetch } from '@/lib/api';
import { useAppStore } from '@/store/useAppStore';
import { getWsUrl, resolveAuthorizedUrl } from '../api';
import type { GCSStateSnapshot } from '../types';

const NON_WILDLIFE = new Set(['person', 'bicycle', 'car', 'motorcycle', 'bus', 'truck', 'chair', 'bottle', 'cell phone', 'laptop']);

interface LiveFrameRes {
  available: boolean;
  image_base64?: string;
  fps?: number;
  detections: Array<{
    detection_id?: number;
    species: string;
    confidence: number;
    x1?: number;
    y1?: number;
    x2?: number;
    y2?: number;
  }>;
  message?: string;
}

export function CameraMonitoringView({ state }: { state: GCSStateSnapshot }) {
  const { apiUrl, pushToast } = useAppStore();
  const [sourceType, setSourceType] = useState<'drone' | 'rtsp' | 'usb' | 'image_folder'>('drone');
  const [sourceUri, setSourceUri] = useState('rtsp://192.168.1.30:554/live');
  const [cameraId, setCameraId] = useState('usb_0');
  const [mjpegFailed, setMjpegFailed] = useState(false);
  const [recording, setRecording] = useState(false);
  const [recordedChunks, setRecordedChunks] = useState<BlobPart[]>([]);
  const [wsDetections, setWsDetections] = useState<LiveFrameRes['detections']>([]);
  const [lastSnapUrl, setLastSnapUrl] = useState<string | null>(null);
  const videoContainerRef = useRef<HTMLDivElement>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);

  const frameQuery = useQuery<LiveFrameRes>({
    queryKey: ['gcs-cam-frame', apiUrl, sourceType, sourceUri],
    queryFn: () => {
      const p = new URLSearchParams({ source_type: sourceType, run_detection: 'true', confidence: '0.35' });
      if (sourceUri.trim()) p.set('source_uri', sourceUri.trim());
      return apiFetch<LiveFrameRes>(`/live/frame?${p.toString()}`);
    },
    refetchInterval: mjpegFailed || sourceType === 'image_folder' ? 900 : false,
    retry: false,
  });

  useEffect(() => {
    const wsUrl = getWsUrl('/ws/detections');
    if (!wsUrl) return;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === 'detection' && Array.isArray(msg.detections)) {
            setWsDetections(msg.detections);
          }
        } catch {
          // ignore
        }
      };
    } catch {
      // ignore
    }
    return () => ws?.close();
  }, [apiUrl]);

  const activeDetections = (mjpegFailed ? (frameQuery.data?.detections ?? []) : wsDetections).filter(
    (d) => !NON_WILDLIFE.has(d.species.toLowerCase())
  );

  async function captureSnapshot() {
    try {
      let b64 = frameQuery.data?.image_base64;
      if (!b64) {
        const p = new URLSearchParams({ source_type: sourceType, source_uri: sourceUri.trim() || '0', run_detection: 'true' });
        const f = await apiFetch<LiveFrameRes>(`/live/frame?${p.toString()}`);
        b64 = f.image_base64;
      }
      if (!b64) {
        pushToast({ title: 'No active video frame for snapshot', variant: 'warning' });
        return;
      }
      const res = await apiFetch<{ filename: string; url: string }>('/live/snapshot', {
        method: 'POST',
        body: JSON.stringify({
          image_base64: b64,
          camera_id: cameraId || sourceType,
          caption: `GCS UAV Snapshot (${state.telemetry.gps.lat?.toFixed(5) ?? 'N/A'}, ${state.telemetry.gps.lon?.toFixed(5) ?? 'N/A'})`,
        }),
      });
      setLastSnapUrl(resolveAuthorizedUrl(res.url));
      pushToast({ title: 'Snapshot saved', description: res.filename, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Snapshot failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  function toggleRecording() {
    if (recording) {
      recorderRef.current?.stop();
      setRecording(false);
      return;
    }
    try {
      const canvas = document.createElement('canvas');
      canvas.width = 640;
      canvas.height = 360;
      const ctx = canvas.getContext('2d');
      if (!ctx || !imgRef.current) {
        pushToast({ title: 'Recording requires an active frame', variant: 'warning' });
        return;
      }
      const stream = canvas.captureStream(10);
      const rec = new MediaRecorder(stream, { mimeType: 'video/webm' });
      const chunks: BlobPart[] = [];
      const timer = window.setInterval(() => {
        if (imgRef.current && imgRef.current.complete) {
          try {
            ctx.drawImage(imgRef.current, 0, 0, canvas.width, canvas.height);
          } catch {
            // cross-origin canvas fallback ignored
          }
        }
      }, 100);
      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunks.push(ev.data);
      };
      rec.onstop = () => {
        window.clearInterval(timer);
        setRecordedChunks(chunks);
        if (chunks.length > 0) {
          const blob = new Blob(chunks, { type: 'video/webm' });
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = `gcs_uav_recording_${Date.now()}.webm`;
          a.click();
          URL.revokeObjectURL(url);
        }
        pushToast({ title: 'UAV recording saved (.webm)', variant: 'success' });
      };
      rec.start(500);
      recorderRef.current = rec;
      setRecording(true);
    } catch (e) {
      pushToast({ title: 'Browser recording unavailable', description: (e as Error).message, variant: 'warning' });
    }
  }

  async function testImageUpload(file?: File) {
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    fd.append('camera_id', 'gcs_uav_upload');
    try {
      const res = await apiFetch<{ count: number; detections: Array<{ species: string; confidence: number }> }>('/detect', {
        method: 'POST',
        body: fd,
      });
      const wildlifeOnly = res.detections.filter((d) => !NON_WILDLIFE.has(d.species.toLowerCase()));
      pushToast({
        title: `Wildlife YOLO: ${wildlifeOnly.length} animal(s)`,
        description: wildlifeOnly.map((d) => `${d.species} ${(d.confidence * 100).toFixed(0)}%`).join(', ') || 'No wildlife detected',
        variant: 'success',
      });
    } catch (e) {
      pushToast({ title: 'Detection failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  const mjpegSrc = resolveAuthorizedUrl(`/live?camera_id=${encodeURIComponent(cameraId)}&conf=0.35`);
  const frameSrc = frameQuery.data?.image_base64 ? `data:image/jpeg;base64,${frameQuery.data.image_base64}` : '';

  return (
    <div className="space-y-4">
      <Card className="border-slate-700/70 bg-slate-950/90">
        <CardHeader className="pb-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="text-sm flex items-center gap-2">
                <Video className="h-4 w-4 text-emerald-400" /> UAV Live Camera &amp; Wildlife YOLO Overlay
              </CardTitle>
              <CardDescription>
                Reuses existing `/live`, `/live/frame`, `/detect`, and `/ws/detections` (wildlife-only filter active).
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={!mjpegFailed || Boolean(frameSrc) ? 'default' : 'warning'}>
                {!mjpegFailed ? 'MJPEG STREAM' : frameSrc ? 'POLLING FALLBACK' : 'NO VIDEO SIGNAL'}
              </Badge>
              <Button size="sm" variant="outline" onClick={captureSnapshot}>
                <Camera className="h-3.5 w-3.5" /> Snapshot
              </Button>
              <Button size="sm" variant={recording ? 'destructive' : 'outline'} onClick={toggleRecording}>
                {recording ? <Square className="h-3.5 w-3.5" /> : <CircleDot className="h-3.5 w-3.5 text-red-400" />}
                {recording ? 'Stop Rec' : 'Record'}
              </Button>
              <Button size="sm" variant="outline" onClick={() => void videoContainerRef.current?.requestFullscreen?.()}>
                <Maximize2 className="h-3.5 w-3.5" /> Fullscreen
              </Button>
              <label className="inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-xs cursor-pointer hover:bg-secondary">
                <Upload className="h-3.5 w-3.5" /> Test Frame
                <input type="file" accept="image/*" className="hidden" onChange={(e) => void testImageUpload(e.target.files?.[0])} />
              </label>
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-2 text-xs">
            <select
              value={sourceType}
              onChange={(e) => {
                setSourceType(e.target.value as typeof sourceType);
                setMjpegFailed(true);
              }}
              className="rounded-md border border-border bg-background px-2.5 py-1.5"
            >
              <option value="drone">Drone RTSP</option>
              <option value="rtsp">RTSP Camera</option>
              <option value="usb">USB Camera (usb_0)</option>
              <option value="image_folder">Sample Trail Images</option>
            </select>
            <input
              value={cameraId}
              onChange={(e) => {
                setCameraId(e.target.value);
                setMjpegFailed(false);
              }}
              placeholder="Camera worker ID (e.g. usb_0)"
              className="w-44 rounded-md border border-border bg-background px-2.5 py-1.5 font-mono-tech"
            />
            <input
              value={sourceUri}
              onChange={(e) => setSourceUri(e.target.value)}
              placeholder="RTSP URL or source URI"
              className="flex-1 min-w-[200px] rounded-md border border-border bg-background px-2.5 py-1.5 font-mono-tech"
            />
          </div>

          <div ref={videoContainerRef} className="relative rounded-xl overflow-hidden border border-slate-800 bg-black min-h-[340px] flex items-center justify-center">
            {!mjpegFailed ? (
              <img
                ref={imgRef}
                src={mjpegSrc}
                alt="UAV Live Stream"
                crossOrigin="anonymous"
                onError={() => setMjpegFailed(true)}
                className="w-full max-h-[540px] object-contain"
              />
            ) : frameSrc ? (
              <img
                ref={imgRef}
                src={frameSrc}
                alt="UAV Frame"
                className="w-full max-h-[540px] object-contain"
              />
            ) : (
              <div className="p-8 text-center text-xs text-slate-400">
                No camera stream currently active for <code>{cameraId || sourceUri}</code>. Switch source to <b>Sample Trail Images</b> or upload a frame above to test YOLO wildlife detection.
              </div>
            )}

            {/* Live HUD GPS + Timestamp Overlay */}
            <div className="absolute top-3 left-3 rounded bg-black/70 px-2.5 py-1 text-[11px] font-mono-tech text-emerald-300">
              GPS: {state.telemetry.gps.lat?.toFixed(5) ?? 'N/A'}, {state.telemetry.gps.lon?.toFixed(5) ?? 'N/A'} | ALT {(state.telemetry.relative_alt_m ?? 0).toFixed(1)}m | {new Date().toLocaleTimeString()}
            </div>
          </div>

          {/* Wildlife Detections Metadata Strip */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
              <div className="font-semibold text-emerald-400 mb-1.5">Live Wildlife Detections ({activeDetections.length})</div>
              {activeDetections.length === 0 ? (
                <div className="text-slate-500">No wildlife detections on current frame.</div>
              ) : (
                <div className="space-y-1 font-mono-tech">
                  {activeDetections.slice(0, 6).map((d, idx) => (
                    <div key={idx} className="flex justify-between">
                      <span className="capitalize text-slate-200">{d.species}</span>
                      <span className="text-emerald-400">{(d.confidence * 100).toFixed(1)}%</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
            {lastSnapUrl && (
              <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 flex items-center gap-3">
                <img src={lastSnapUrl} alt="Last Snapshot" className="h-16 w-24 object-cover rounded border border-slate-700" />
                <div className="text-slate-300">
                  <div className="font-semibold">Latest Snapshot Captured</div>
                  <div className="text-[11px] text-slate-400">Chunks recorded this session: {recordedChunks.length}</div>
                </div>
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
