import { useCallback, useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Camera,
  Maximize2,
  Pause,
  Play,
  Radio,
  Video,
  Moon,
  Flame,
  Upload,
} from 'lucide-react';
import { apiFetch, getWsUrl, resolveAuthorizedUrl } from '@/lib/api';
import { CameraInfo } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useAppStore } from '@/store/useAppStore';
import { BrowserWebcamFeed, type WebcamDetection } from '@/components/live/BrowserWebcamFeed';

interface FrameResponse {
  available: boolean;
  source_type: string;
  image_base64?: string;
  detections: Array<{
    detection_id: number;
    species: string;
    confidence: number;
    x1: number;
    y1: number;
    x2: number;
    y2: number;
  }>;
  count?: number;
  detection_error?: string | null;
  fps: number;
  capabilities: {
    night_vision: boolean;
    thermal: boolean;
  };
  message?: string;
}

export function LiveMonitoringPage() {
  const { apiUrl, pushToast } = useAppStore();
  const [sourceType, setSourceType] = useState('browser_webcam');
  const [sourceUri, setSourceUri] = useState('');
  const [selectedCameraId, setSelectedCameraId] = useState<string>('browser_webcam');
  const [confidence, setConfidence] = useState(0.35);
  const [speciesFilter, setSpeciesFilter] = useState('all');
  const [paused, setPaused] = useState(false);
  const [nightVision, setNightVision] = useState(false);
  const [thermal, setThermal] = useState(false);
  const [wsEvents, setWsEvents] = useState<string[]>([]);
  const [wsFps, setWsFps] = useState<number>(0);
  const [wsLatestDetections, setWsLatestDetections] = useState<FrameResponse['detections']>([]);
  const [webcamDetections, setWebcamDetections] = useState<WebcamDetection[]>([]);
  const [webcamFps, setWebcamFps] = useState<number>(0);
  const [mjpegError, setMjpegError] = useState(false);
  const [uploadResult, setUploadResult] = useState<string | null>(null);
  const gridRef = useRef<HTMLDivElement>(null);
  const webcamSnapGetterRef = useRef<(() => string | null) | null>(null);

  const isBrowserWebcam = sourceType === 'browser_webcam';

  const handleWebcamDetections = useCallback((dets: WebcamDetection[], fpsVal: number) => {
    setWebcamDetections(dets);
    setWebcamFps(fpsVal);
  }, []);

  const handleRegisterSnap = useCallback((fn: (() => string | null) | null) => {
    webcamSnapGetterRef.current = fn;
  }, []);

  const camerasQuery = useQuery<{ cameras: Array<CameraInfo & { status?: string }> }>({
    queryKey: ['cameras', apiUrl],
    queryFn: () => apiFetch<{ cameras: Array<CameraInfo & { status?: string }> }>('/cameras'),
    retry: 1,
  });

  const activeWorkerCam = (camerasQuery.data?.cameras ?? []).find(
    (c) =>
      c.camera_id === selectedCameraId ||
      (c.camera_type === sourceType && c.url === sourceUri && c.status === 'running')
  );
  const effectiveCamId =
    sourceType === 'usb'
      ? `usb_${sourceUri.trim() || '0'}`
      : activeWorkerCam?.status === 'running'
        ? activeWorkerCam.camera_id
        : '';
  const useMjpegStream = !isBrowserWebcam && !paused && Boolean(effectiveCamId) && !mjpegError;

  const frameQuery = useQuery<FrameResponse>({
    queryKey: ['live-frame', apiUrl, sourceType, sourceUri, confidence, nightVision, thermal],
    queryFn: () => {
      const params = new URLSearchParams({
        source_type: sourceType,
        confidence: String(confidence),
        night_vision: String(nightVision),
        thermal: String(thermal),
        run_detection: 'true',
      });
      if (sourceUri.trim()) params.set('source_uri', sourceUri.trim());
      return apiFetch<FrameResponse>(`/live/frame?${params.toString()}`);
    },
    enabled: !isBrowserWebcam && !paused && !useMjpegStream,
    refetchInterval: !isBrowserWebcam && !paused && !useMjpegStream ? 500 : false,
    retry: false,
  });

  useEffect(() => {
    setMjpegError(false);
  }, [effectiveCamId, sourceType, sourceUri, apiUrl]);

  useEffect(() => {
    const wsUrl = getWsUrl('/ws/detections');
    if (!wsUrl) return;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data);
          if (data.type === 'detection') {
            if (typeof data.fps === 'number' && data.fps > 0) {
              setWsFps(data.fps);
            }
            if (Array.isArray(data.detections)) {
              setWsLatestDetections(data.detections);
            }
            if (data.count > 0) {
              const line = `[${new Date().toLocaleTimeString()}] ${data.count} detection(s) on ${data.camera_id}`;
              setWsEvents((prev) => [line, ...prev.slice(0, 14)]);
            }
          }
        } catch {
          // ignore
        }
      };
    } catch {
      // ignore ws error when offline
    }
    return () => ws?.close();
  }, [apiUrl]);

  const activeDetections = isBrowserWebcam
    ? webcamDetections
    : useMjpegStream
      ? wsLatestDetections
      : (frameQuery.data?.detections ?? []);
  const filteredDetections = activeDetections.filter(
    (d) => speciesFilter === 'all' || d.species.toLowerCase() === speciesFilter.toLowerCase()
  );

  const uniqueSpecies = Array.from(
    new Set(activeDetections.map((d) => d.species))
  );

  async function takeSnapshot() {
    try {
      let b64 = isBrowserWebcam ? webcamSnapGetterRef.current?.() ?? undefined : frameQuery.data?.image_base64;
      if (!b64 && !isBrowserWebcam) {
        const params = new URLSearchParams({
          source_type: sourceType,
          source_uri: sourceUri.trim() || '0',
          confidence: String(confidence),
          night_vision: String(nightVision),
          thermal: String(thermal),
          run_detection: 'true',
        });
        const snapFrame = await apiFetch<FrameResponse>(`/live/frame?${params.toString()}`);
        b64 = snapFrame.image_base64;
      }
      if (!b64) {
        pushToast({ title: 'No active frame to snapshot', variant: 'warning' });
        return;
      }
      const res = await apiFetch<{ filename: string }>('/live/snapshot', {
        method: 'POST',
        body: JSON.stringify({
          image_base64: b64,
          camera_id: effectiveCamId || sourceType,
          caption: `Live snapshot (${effectiveCamId || sourceType})`,
        }),
      });
      pushToast({ title: 'Snapshot saved', description: res.filename, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Snapshot failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function handleQuickUpload(file?: File) {
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    fd.append('confidence_threshold', String(confidence));
    fd.append('camera_id', sourceType);
    try {
      const res = await apiFetch<{ count: number; detections: Array<{ species: string; confidence: number }> }>(
        '/detect',
        { method: 'POST', body: fd }
      );
      const summary = res.detections.map((d) => `${d.species} (${(d.confidence * 100).toFixed(0)}%)`).join(', ');
      setUploadResult(`Detected ${res.count}: ${summary || 'None'}`);
      pushToast({ title: `YOLO Detection: ${res.count} found`, description: summary || 'No animals detected', variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Detection failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  const supportsNight = frameQuery.data?.capabilities?.night_vision ?? true;
  const supportsThermal = frameQuery.data?.capabilities?.thermal ?? false;

  return (
    <div className="space-y-6" ref={gridRef}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold">Live Monitoring</h1>
          <p className="text-xs text-muted-foreground">
            Multi-camera grid using `utils/video_sources.py` &amp; `AnimalDetector`
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => setPaused((p) => !p)}>
            {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
            {paused ? 'Resume' : 'Pause'}
          </Button>
          <Button variant="outline" size="sm" onClick={takeSnapshot}>
            <Camera className="h-3.5 w-3.5" /> Snapshot
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled
            title="Coming soon — server-side MP4 clip recording pipeline not enabled yet"
          >
            <Radio className="h-3.5 w-3.5 text-red-400" /> Record (Coming soon)
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => gridRef.current?.requestFullscreen().catch(() => {})}
          >
            <Maximize2 className="h-3.5 w-3.5" /> Fullscreen
          </Button>
        </div>
      </div>

      {/* Controls Bar */}
      <Card className="glass-card">
        <CardContent className="p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4 items-end">
          <div>
            <label className="text-[11px] font-mono-tech text-muted-foreground block mb-1">Video Source</label>
            <select
              value={sourceType}
              onChange={(e) => {
                const v = e.target.value;
                setSourceType(v);
                if (v === 'image_folder') setSourceUri('datasets/sample_images');
                else if (v === 'video_file') setSourceUri('datasets/sample_videos/sample.mp4');
                else if (v === 'usb') setSourceUri('0');
                else setSourceUri('');
              }}
              className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs"
            >
              <option value="browser_webcam">Browser Webcam (This Device / Hosted)</option>
              <option value="ip_camera">Mobile / Wi-Fi IP Camera Link</option>
              <option value="rtsp">RTSP Stream Link</option>
              <option value="drone">Drone Stream</option>
              <option value="usb">Server USB Camera (Device 0)</option>
              <option value="image_folder">Sample Image Folder</option>
              <option value="video_file">Sample Video File</option>
            </select>
          </div>

          <div>
            <label className="text-[11px] font-mono-tech text-muted-foreground block mb-1">Source URI / Index</label>
            <input
              value={sourceUri}
              onChange={(e) => setSourceUri(e.target.value)}
              disabled={isBrowserWebcam}
              placeholder={
                isBrowserWebcam
                  ? 'Uses browser camera permission'
                  : sourceType === 'ip_camera'
                    ? 'http://192.168.1.5:8080/video'
                    : '0 or rtsp://...'
              }
              className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-mono-tech disabled:opacity-60"
            />
          </div>

          <div>
            <label className="text-[11px] font-mono-tech text-muted-foreground block mb-1">
              Confidence: {confidence.toFixed(2)}
            </label>
            <input
              type="range"
              min={0.1}
              max={0.95}
              step={0.05}
              value={confidence}
              onChange={(e) => setConfidence(Number(e.target.value))}
              className="w-full accent-emerald-500"
            />
          </div>

          <div>
            <label className="text-[11px] font-mono-tech text-muted-foreground block mb-1">Species Filter</label>
            <select
              value={speciesFilter}
              onChange={(e) => setSpeciesFilter(e.target.value)}
              className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs"
            >
              <option value="all">All Species</option>
              {uniqueSpecies.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            {supportsNight && (
              <Button
                variant={nightVision ? 'default' : 'outline'}
                size="sm"
                onClick={() => setNightVision((n) => !n)}
                className="flex-1"
              >
                <Moon className="h-3.5 w-3.5" /> Night
              </Button>
            )}
            {supportsThermal && (
              <Button
                variant={thermal ? 'warning' : 'outline'}
                size="sm"
                onClick={() => setThermal((t) => !t)}
                className="flex-1"
              >
                <Flame className="h-3.5 w-3.5" /> Thermal
              </Button>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Multi-Camera Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="glass-card lg:col-span-2">
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Video className="h-4 w-4 text-emerald-400" />
                Primary Feed ({sourceType})
              </CardTitle>
              <CardDescription>
                {filteredDetections.length} detection(s) shown
              </CardDescription>
            </div>
            <Badge>
              {isBrowserWebcam
                ? `${webcamFps || 0} FPS (Browser)`
                : useMjpegStream
                  ? `${wsFps || 24} FPS (MJPEG)`
                  : `${frameQuery.data?.fps ?? 0} FPS`}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-3">
            {(sourceType === 'ip_camera' || sourceType === 'rtsp') && (
              <div className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-2 text-xs text-sky-200">
                <strong>Mobile / Wi-Fi Camera:</strong> Paste your stream link above (e.g., Android <em>IP Webcam</em> app <code>http://&lt;phone-ip&gt;:8080/video</code> or <code>rtsp://...</code>). For direct mobile streaming on the hosted site without Wi-Fi port forwarding, open this page on your phone and pick <strong>Browser Webcam → Flip (Back)</strong>.
              </div>
            )}
            {!isBrowserWebcam && frameQuery.data?.detection_error && (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-300 font-mono-tech">
                YOLO inference notice: {frameQuery.data.detection_error}
              </div>
            )}
            {isBrowserWebcam ? (
              <BrowserWebcamFeed
                confidence={confidence}
                paused={paused}
                nightVision={nightVision}
                speciesFilter={speciesFilter}
                onDetections={handleWebcamDetections}
                onRegisterSnapshotGetter={handleRegisterSnap}
              />
            ) : useMjpegStream ? (
              <img
                src={resolveAuthorizedUrl(`/live?camera_id=${encodeURIComponent(effectiveCamId)}&conf=${confidence}&night_vision=${nightVision}&thermal=${thermal}`)}
                alt="Live MJPEG camera stream"
                onError={() => setMjpegError(true)}
                className="w-full aspect-video object-contain rounded-lg bg-black border border-border"
              />
            ) : frameQuery.data?.available && frameQuery.data.image_base64 ? (
              <img
                src={frameQuery.data.image_base64}
                alt="Live camera feed"
                className="w-full aspect-video object-contain rounded-lg bg-black border border-border"
              />
            ) : (
              <div className="aspect-video rounded-lg border border-dashed border-border flex flex-col items-center justify-center p-6 text-center text-xs text-muted-foreground">
                {paused ? 'Stream paused.' : frameQuery.data?.message || 'Camera source offline or unsupported in current environment.'}
              </div>
            )}

            {/* Quick Image Upload to /detect */}
            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border/60">
              <label className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer text-emerald-400 hover:underline">
                <Upload className="h-3.5 w-3.5" />
                <span>Test image via POST /detect</span>
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => handleQuickUpload(e.target.files?.[0])}
                />
              </label>
              {uploadResult && <span className="text-xs font-mono-tech text-muted-foreground">{uploadResult}</span>}
            </div>
          </CardContent>
        </Card>

        {/* Configured Cameras & Live WS Detections */}
        <div className="space-y-4">
          <Card className="glass-card">
            <CardHeader>
              <CardTitle>Camera Channels</CardTitle>
              <CardDescription>Click to switch active stream</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {(camerasQuery.data?.cameras ?? []).map((c) => (
                <button
                  key={c.camera_id}
                  onClick={() => {
                    setSelectedCameraId(c.camera_id);
                    setSourceType(c.camera_type);
                    setSourceUri(c.url);
                  }}
                  className="w-full flex items-center justify-between rounded-lg border border-border/70 px-3 py-2 text-xs hover:border-emerald-500/50 transition text-left"
                >
                  <div>
                    <div className="font-semibold">{c.name}</div>
                    <div className="text-[10px] font-mono-tech text-muted-foreground">{c.camera_type}</div>
                  </div>
                  <Badge variant={c.active ? 'default' : 'secondary'}>
                    {c.active ? 'Ready' : 'Standby'}
                  </Badge>
                </button>
              ))}
            </CardContent>
          </Card>

          <Card className="glass-card">
            <CardHeader>
              <CardTitle>Live WebSocket Detections</CardTitle>
              <CardDescription>Streamed from /ws/detections</CardDescription>
            </CardHeader>
            <CardContent>
              {wsEvents.length === 0 ? (
                <div className="text-xs text-muted-foreground py-4 text-center">
                  Waiting for detection events on /ws/detections...
                </div>
              ) : (
                <div className="space-y-1.5 text-[11px] font-mono-tech max-h-48 overflow-y-auto">
                  {wsEvents.map((line, i) => (
                    <div key={i} className="rounded bg-secondary/60 px-2 py-1">{line}</div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
