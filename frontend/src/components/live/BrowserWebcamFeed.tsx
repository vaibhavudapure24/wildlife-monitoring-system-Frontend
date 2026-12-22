import { useCallback, useEffect, useRef, useState } from 'react';
import { Camera, RefreshCw, ShieldCheck, Video, VideoOff } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';

export interface WebcamDetection {
  detection_id?: number;
  species: string;
  confidence: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

const PREF_ENABLED_KEY = 'wildlife_browser_cam_enabled';
const PREF_FACING_KEY = 'wildlife_browser_cam_facing';
const PREF_DEVICE_KEY = 'wildlife_browser_cam_device';

function boxColor(label: string): string {
  const l = label.toLowerCase();
  if (l === 'person') return '#f43f5e';
  if (['elephant', 'tiger', 'lion', 'leopard', 'bear', 'zebra', 'giraffe', 'rhino', 'deer'].includes(l)) {
    return '#10b981';
  }
  return '#38bdf8';
}

export interface BrowserWebcamFeedProps {
  confidence: number;
  paused: boolean;
  nightVision: boolean;
  speciesFilter: string;
  onDetections: (detections: WebcamDetection[], fps: number, latencyMs: number) => void;
  onRegisterSnapshotGetter: (fn: (() => string | null) | null) => void;
}

export function BrowserWebcamFeed({
  confidence,
  paused,
  nightVision,
  speciesFilter,
  onDetections,
  onRegisterSnapshotGetter,
}: BrowserWebcamFeedProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const captureRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const inFlightRef = useRef(false);
  const latestDetectionsRef = useRef<WebcamDetection[]>([]);

  const [permState, setPermState] = useState<'unknown' | 'prompt' | 'granted' | 'denied'>('unknown');
  const [active, setActive] = useState(false);
  const [starting, setStarting] = useState(false);
  const [detectEnabled, setDetectEnabled] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [facingMode, setFacingMode] = useState<'user' | 'environment'>(
    () => (localStorage.getItem(PREF_FACING_KEY) as 'user' | 'environment') || 'user'
  );
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>(
    () => localStorage.getItem(PREF_DEVICE_KEY) || ''
  );
  const [latencyMs, setLatencyMs] = useState(0);
  const [fps, setFps] = useState(0);
  const [lastCount, setLastCount] = useState(0);

  const stopStream = useCallback((clearPreference = false) => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    const ov = overlayRef.current;
    if (ov) {
      const ctx = ov.getContext('2d');
      ctx?.clearRect(0, 0, ov.width, ov.height);
    }
    setActive(false);
    setFps(0);
    setLastCount(0);
    latestDetectionsRef.current = [];
    if (clearPreference) {
      localStorage.setItem(PREF_ENABLED_KEY, '0');
    }
  }, []);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const list = await navigator.mediaDevices.enumerateDevices();
      const vids = list.filter((d) => d.kind === 'videoinput');
      setDevices(vids);
    } catch {
      // ignore
    }
  }, []);

  const startCamera = useCallback(
    async (opts?: { facing?: 'user' | 'environment'; deviceId?: string }) => {
      setError(null);
      if (!navigator.mediaDevices?.getUserMedia) {
        setError('Browser camera API unavailable. Open the site over HTTPS (or http://localhost).');
        return;
      }

      setStarting(true);
      try {
        if (streamRef.current) {
          streamRef.current.getTracks().forEach((t) => t.stop());
          streamRef.current = null;
        }
        const useFacing = opts?.facing ?? facingMode;
        const useDeviceId = opts?.deviceId !== undefined ? opts.deviceId : selectedDeviceId;

        const videoConstraints: MediaTrackConstraints = useDeviceId
          ? { deviceId: { exact: useDeviceId }, width: { ideal: 640 }, height: { ideal: 480 } }
          : { facingMode: { ideal: useFacing }, width: { ideal: 640 }, height: { ideal: 480 } };

        let stream: MediaStream;
        try {
          stream = await navigator.mediaDevices.getUserMedia({ video: videoConstraints, audio: false });
        } catch {
          // Fallback to any available video camera if saved device/facing constraint fails
          stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
        }

        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => {});
        }
        localStorage.setItem(PREF_ENABLED_KEY, '1');
        setPermState('granted');
        setActive(true);
        void refreshDevices();
      } catch (err) {
        const name = (err as DOMException)?.name || '';
        if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
          setPermState('denied');
          setError('Camera permission was denied. Allow camera access in your browser site settings (lock icon near URL), then click Retry.');
        } else if (name === 'NotFoundError') {
          setError('No webcam found on this device.');
        } else {
          setError((err as Error)?.message || 'Unable to access camera.');
        }
        setActive(false);
      } finally {
        setStarting(false);
      }
    },
    [facingMode, selectedDeviceId, refreshDevices]
  );

  // Check persisted browser camera permission on mount; auto-start when already granted
  useEffect(() => {
    let cancelled = false;
    let statusRef: PermissionStatus | null = null;

    const autoCheck = async () => {
      const wantEnabled = localStorage.getItem(PREF_ENABLED_KEY) === '1';
      try {
        if (navigator.permissions?.query) {
          const st = await navigator.permissions.query({ name: 'camera' as PermissionName });
          if (cancelled) return;
          statusRef = st;
          setPermState(st.state);
          st.onchange = () => setPermState(st.state);
          if (st.state === 'granted' && wantEnabled) {
            void startCamera();
            return;
          }
        } else if (wantEnabled) {
          // Firefox fallback: check whether enumerateDevices already reveals device labels (permission previously remembered)
          const list = await navigator.mediaDevices?.enumerateDevices?.();
          if (!cancelled && list?.some((d) => d.kind === 'videoinput' && d.label)) {
            setPermState('granted');
            void startCamera();
            return;
          }
          setPermState('prompt');
        }
      } catch {
        // Permissions API unsupported for 'camera'
        if (!cancelled) setPermState('prompt');
      }
    };

    void autoCheck();
    return () => {
      cancelled = true;
      if (statusRef) statusRef.onchange = null;
      stopStream(false);
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Draw detection boxes onto overlay canvas synchronized with displayed video dimensions
  const drawOverlay = useCallback(
    (detections: WebcamDetection[], srcW: number, srcH: number) => {
      const ov = overlayRef.current;
      const vid = videoRef.current;
      if (!ov || !vid) return;
      const dispW = vid.clientWidth || srcW;
      const dispH = vid.clientHeight || srcH;
      if (ov.width !== dispW || ov.height !== dispH) {
        ov.width = dispW;
        ov.height = dispH;
      }
      const ctx = ov.getContext('2d');
      if (!ctx) return;
      ctx.clearRect(0, 0, dispW, dispH);

      const scaleX = dispW / Math.max(1, srcW);
      const scaleY = dispH / Math.max(1, srcH);

      const visible = detections.filter(
        (d) => speciesFilter === 'all' || d.species.toLowerCase() === speciesFilter.toLowerCase()
      );
      ctx.font = 'bold 12px monospace';
      for (const d of visible) {
        const x = d.x1 * scaleX;
        const y = d.y1 * scaleY;
        const w = (d.x2 - d.x1) * scaleX;
        const h = (d.y2 - d.y1) * scaleY;
        const col = boxColor(d.species);
        ctx.strokeStyle = col;
        ctx.lineWidth = 2;
        ctx.strokeRect(x, y, w, h);

        const label = `${d.species} ${(d.confidence * 100).toFixed(0)}%`;
        const tw = ctx.measureText(label).width + 10;
        const ly = Math.max(0, y - 20);
        ctx.fillStyle = col;
        ctx.fillRect(x, ly, tw, 20);
        ctx.fillStyle = '#0f172a';
        ctx.fillText(label, x + 5, ly + 14);
      }
    },
    [speciesFilter]
  );

  // Register composited snapshot helper for parent Snapshot button
  useEffect(() => {
    onRegisterSnapshotGetter(() => {
      const vid = videoRef.current;
      if (!vid || !vid.videoWidth || !active) return null;
      const c = document.createElement('canvas');
      c.width = vid.videoWidth;
      c.height = vid.videoHeight;
      const ctx = c.getContext('2d');
      if (!ctx) return null;
      ctx.drawImage(vid, 0, 0, c.width, c.height);
      const dets = latestDetectionsRef.current;
      ctx.font = 'bold 14px monospace';
      for (const d of dets) {
        const col = boxColor(d.species);
        ctx.strokeStyle = col;
        ctx.lineWidth = 3;
        ctx.strokeRect(d.x1, d.y1, d.x2 - d.x1, d.y2 - d.y1);
        const label = `${d.species} ${(d.confidence * 100).toFixed(0)}%`;
        const tw = ctx.measureText(label).width + 10;
        const ly = Math.max(0, d.y1 - 22);
        ctx.fillStyle = col;
        ctx.fillRect(d.x1, ly, tw, 22);
        ctx.fillStyle = '#0f172a';
        ctx.fillText(label, d.x1 + 5, ly + 15);
      }
      return c.toDataURL('image/jpeg', 0.9);
    });
    return () => onRegisterSnapshotGetter(null);
  }, [active, onRegisterSnapshotGetter]);

  // Non-overlapping frame capture -> POST /detect?return_image=false loop
  useEffect(() => {
    if (!active || paused || !detectEnabled) {
      if (active && !detectEnabled) {
        const ov = overlayRef.current;
        ov?.getContext('2d')?.clearRect(0, 0, ov.width, ov.height);
        onDetections([], 0, 0);
      }
      return;
    }

    let cancelled = false;
    let timerId: number | undefined;

    const runTick = async () => {
      if (cancelled) return;
      const vid = videoRef.current;
      const cap = captureRef.current;
      if (!vid || !cap || vid.readyState < 2 || !vid.videoWidth || inFlightRef.current) {
        timerId = window.setTimeout(() => void runTick(), 250);
        return;
      }

      inFlightRef.current = true;
      const targetW = Math.min(640, vid.videoWidth);
      const targetH = Math.round((vid.videoHeight / vid.videoWidth) * targetW);
      cap.width = targetW;
      cap.height = targetH;
      const ctx = cap.getContext('2d');
      if (!ctx) {
        inFlightRef.current = false;
        return;
      }
      ctx.drawImage(vid, 0, 0, targetW, targetH);

      const t0 = performance.now();
      try {
        const blob = await new Promise<Blob | null>((resolve) =>
          cap.toBlob((b) => resolve(b), 'image/jpeg', 0.72)
        );
        if (!blob || cancelled) return;

        const fd = new FormData();
        fd.append('file', blob, 'webcam_frame.jpg');
        fd.append('confidence_threshold', String(confidence));
        fd.append('camera_id', 'browser_webcam');

        const res = await apiFetch<{
          count: number;
          detections: WebcamDetection[];
          latency_ms?: number;
        }>('/detect?return_image=false', { method: 'POST', body: fd });

        if (cancelled) return;
        const dets = Array.isArray(res.detections) ? res.detections : [];
        const elapsed = Math.max(1, Math.round(performance.now() - t0));
        const estFps = Number((1000 / Math.max(elapsed, 1)).toFixed(1));
        latestDetectionsRef.current = dets;
        setLatencyMs(elapsed);
        setFps(estFps);
        setLastCount(dets.length);
        drawOverlay(dets, targetW, targetH);
        onDetections(dets, estFps, elapsed);
      } catch {
        // Skip transient frame errors silently to keep video smooth
      } finally {
        inFlightRef.current = false;
        if (!cancelled) {
          timerId = window.setTimeout(() => void runTick(), 400);
        }
      }
    };

    timerId = window.setTimeout(() => void runTick(), 200);
    return () => {
      cancelled = true;
      if (timerId !== undefined) window.clearTimeout(timerId);
    };
  }, [active, paused, detectEnabled, confidence, drawOverlay, onDetections]);

  function handleFlipFacing() {
    const next = facingMode === 'user' ? 'environment' : 'user';
    setFacingMode(next);
    setSelectedDeviceId('');
    localStorage.setItem(PREF_FACING_KEY, next);
    localStorage.removeItem(PREF_DEVICE_KEY);
    if (active) void startCamera({ facing: next, deviceId: '' });
  }

  return (
    <div className="space-y-3">
      <div className="relative w-full aspect-video rounded-lg bg-black border border-border overflow-hidden">
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          className={`w-full h-full object-contain ${nightVision ? 'grayscale contrast-150 brightness-125 sepia-[.8] hue-rotate-60 saturate-200' : ''}`}
        />
        <canvas
          ref={overlayRef}
          className="absolute inset-0 w-full h-full pointer-events-none"
        />
        <canvas ref={captureRef} className="hidden" />

        {!active && (
          <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center bg-slate-950/90 space-y-3">
            <div className="h-12 w-12 rounded-2xl bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center">
              <Camera className="h-6 w-6 text-emerald-400" />
            </div>
            <div className="space-y-1 max-w-md">
              <div className="font-display text-sm font-bold text-slate-100">
                Use Your Device Webcam on This Website
              </div>
              <p className="text-xs text-slate-400">
                Click once to grant browser camera access. Once allowed, your browser remembers the permission so future visits auto-start without asking again.
              </p>
            </div>
            {error && (
              <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/40 rounded-lg px-3 py-2 max-w-md">
                {error}
              </div>
            )}
            <Button
              type="button"
              onClick={() => void startCamera()}
              disabled={starting}
              className="gap-2"
            >
              <Video className="h-4 w-4" />
              {starting ? 'Requesting Camera...' : permState === 'denied' ? 'Retry Camera Permission' : 'Enable Camera'}
            </Button>
          </div>
        )}

        {active && (
          <div className="absolute top-2 left-2 flex flex-wrap items-center gap-1.5">
            <Badge className="bg-emerald-600/90 text-white text-[10px] gap-1">
              <ShieldCheck className="h-3 w-3" /> LIVE WEBCAM
            </Badge>
            <Badge variant="outline" className="bg-black/70 text-[10px] font-mono-tech">
              {detectEnabled ? `YOLO: ${lastCount} det · ${latencyMs}ms · ${fps} FPS` : 'Preview Only'}
            </Badge>
          </div>
        )}
      </div>

      {/* Webcam Controls */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {active ? (
          <Button type="button" size="sm" variant="outline" onClick={() => stopStream(true)}>
            <VideoOff className="h-3.5 w-3.5 mr-1 text-rose-400" />
            Stop Camera
          </Button>
        ) : (
          <Button type="button" size="sm" variant="outline" onClick={() => void startCamera()} disabled={starting}>
            <Video className="h-3.5 w-3.5 mr-1 text-emerald-400" />
            Start Camera
          </Button>
        )}

        <Button
          type="button"
          size="sm"
          variant={detectEnabled ? 'default' : 'outline'}
          onClick={() => setDetectEnabled((d) => !d)}
        >
          AI Detection: {detectEnabled ? 'ON' : 'OFF'}
        </Button>

        <Button type="button" size="sm" variant="outline" onClick={handleFlipFacing}>
          <RefreshCw className="h-3.5 w-3.5 mr-1" />
          Flip ({facingMode === 'user' ? 'Front' : 'Back'})
        </Button>

        {devices.length > 1 && (
          <select
            value={selectedDeviceId}
            onChange={(e) => {
              const id = e.target.value;
              setSelectedDeviceId(id);
              if (id) localStorage.setItem(PREF_DEVICE_KEY, id);
              else localStorage.removeItem(PREF_DEVICE_KEY);
              if (active) void startCamera({ deviceId: id });
            }}
            className="rounded-md border border-border bg-background px-2 py-1 text-xs"
          >
            <option value="">Default Camera</option>
            {devices.map((d, idx) => (
              <option key={d.deviceId} value={d.deviceId}>
                {d.label || `Camera ${idx + 1}`}
              </option>
            ))}
          </select>
        )}

        <span className="ml-auto text-[10px] font-mono-tech text-muted-foreground">
          Permission: {permState}
        </span>
      </div>
    </div>
  );
}
