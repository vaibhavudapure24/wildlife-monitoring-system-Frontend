import { useCallback, useEffect, useRef, useState } from 'react';
import { Camera, RefreshCw, ShieldAlert, ShieldCheck, Video, VideoOff } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';

export interface WebcamDetection {
  detection_id?: number;
  tracking_id?: number;
  speed_mps?: number;
  species: string;
  confidence: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

interface SmoothedBox {
  key: string;
  species: string;
  tracking_id?: number;
  confidence: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  tx1: number;
  ty1: number;
  tx2: number;
  ty2: number;
  srcW: number;
  srcH: number;
  lastSeenMs: number;
}

const PREF_ENABLED_KEY = 'wildlife_browser_cam_enabled';
const PREF_FACING_KEY = 'wildlife_browser_cam_facing';
const PREF_DEVICE_KEY = 'wildlife_browser_cam_device';

function boxColor(label: string, alertLevel: string): string {
  if (alertLevel === 'RED') return '#ef4444';
  const l = label.toLowerCase();
  if (l === 'person') return alertLevel === 'YELLOW' ? '#f59e0b' : '#f43f5e';
  if (['elephant', 'tiger', 'lion', 'leopard', 'bear', 'zebra', 'giraffe', 'rhino', 'deer'].includes(l)) {
    return '#10b981';
  }
  return '#38bdf8';
}

/** Exact pixel rect of `object-contain` video inside its container element (eliminates letterbox offset). */
function getVideoContentRect(vid: HTMLVideoElement): { x: number; y: number; w: number; h: number } {
  const cw = vid.clientWidth || 1;
  const ch = vid.clientHeight || 1;
  const vw = vid.videoWidth || cw;
  const vh = vid.videoHeight || ch;
  const scale = Math.min(cw / vw, ch / vh);
  const w = vw * scale;
  const h = vh * scale;
  return { x: (cw - w) * 0.5, y: (ch - h) * 0.5, w, h };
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
  const lastDbLogMsRef = useRef(0);
  const latestDetectionsRef = useRef<WebcamDetection[]>([]);
  const smoothedMapRef = useRef<Map<string, SmoothedBox>>(new Map());
  const alertLevelRef = useRef<'GREEN' | 'YELLOW' | 'RED'>('GREEN');
  const speciesFilterRef = useRef(speciesFilter);
  speciesFilterRef.current = speciesFilter;

  const [permState, setPermState] = useState<'unknown' | 'prompt' | 'granted' | 'denied'>('unknown');
  const [active, setActive] = useState(false);
  const [starting, setStarting] = useState(false);
  const [detectEnabled, setDetectEnabled] = useState(true);
  const [fastMode, setFastMode] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [netState, setNetState] = useState<'LIVE' | 'SYNCING' | 'SLOW' | 'OFFLINE'>('SYNCING');
  const failStreakRef = useRef(0);
  const [facingMode, setFacingMode] = useState<'user' | 'environment'>(
    () => (localStorage.getItem(PREF_FACING_KEY) as 'user' | 'environment') || 'user'
  );
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>(
    () => localStorage.getItem(PREF_DEVICE_KEY) || ''
  );
  const [latencyMs, setLatencyMs] = useState(0);
  const [inferenceMs, setInferenceMs] = useState(0);
  const [fps, setFps] = useState(0);
  const [lastCount, setLastCount] = useState(0);
  const [threatLevel, setThreatLevel] = useState<'GREEN' | 'YELLOW' | 'RED'>('GREEN');
  const [threatType, setThreatType] = useState<string | null>(null);

  alertLevelRef.current = threatLevel;

  const stopStream = useCallback((clearPreference = false) => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    smoothedMapRef.current.clear();
    latestDetectionsRef.current = [];
    const ov = overlayRef.current;
    ov?.getContext('2d')?.clearRect(0, 0, ov.width, ov.height);
    setActive(false);
    setFps(0);
    setLastCount(0);
    setThreatLevel('GREEN');
    setThreatType(null);
    if (clearPreference) {
      localStorage.setItem(PREF_ENABLED_KEY, '0');
    }
  }, []);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const list = await navigator.mediaDevices.enumerateDevices();
      setDevices(list.filter((d) => d.kind === 'videoinput'));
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
          const list = await navigator.mediaDevices?.enumerateDevices?.();
          if (!cancelled && list?.some((d) => d.kind === 'videoinput' && d.label)) {
            setPermState('granted');
            void startCamera();
            return;
          }
          setPermState('prompt');
        }
      } catch {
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

  // Optimistic 60fps requestAnimationFrame overlay renderer with EMA box smoothing + exact letterbox mapping
  useEffect(() => {
    if (!active) return;
    let rafId = 0;
    const FADE_MS = 1400;

    const drawLoop = () => {
      const ov = overlayRef.current;
      const vid = videoRef.current;
      if (ov && vid) {
        const cw = vid.clientWidth || 1;
        const ch = vid.clientHeight || 1;
        if (ov.width !== cw || ov.height !== ch) {
          ov.width = cw;
          ov.height = ch;
        }
        const ctx = ov.getContext('2d');
        if (ctx) {
          ctx.clearRect(0, 0, cw, ch);
          if (detectEnabled) {
            const rect = getVideoContentRect(vid);
            const now = performance.now();
            const map = smoothedMapRef.current;
            const filter = speciesFilterRef.current.toLowerCase();

            ctx.font = 'bold 12px monospace';
            for (const [key, b] of Array.from(map.entries())) {
              const age = now - b.lastSeenMs;
              if (age > FADE_MS) {
                map.delete(key);
                continue;
              }
              if (filter !== 'all' && b.species.toLowerCase() !== filter) continue;

              // Optimistic lerp smoothing toward latest target bbox
              const alpha = 0.28;
              b.x1 += (b.tx1 - b.x1) * alpha;
              b.y1 += (b.ty1 - b.y1) * alpha;
              b.x2 += (b.tx2 - b.x2) * alpha;
              b.y2 += (b.ty2 - b.y2) * alpha;

              const sx = rect.w / Math.max(1, b.srcW);
              const sy = rect.h / Math.max(1, b.srcH);
              const x = rect.x + b.x1 * sx;
              const y = rect.y + b.y1 * sy;
              const w = (b.x2 - b.x1) * sx;
              const h = (b.y2 - b.y1) * sy;

              const fade = age < 600 ? 1.0 : Math.max(0.15, 1 - (age - 600) / (FADE_MS - 600));
              const col = boxColor(b.species, alertLevelRef.current);
              ctx.globalAlpha = fade;
              ctx.strokeStyle = col;
              ctx.lineWidth = alertLevelRef.current === 'RED' ? 3 : 2;
              ctx.strokeRect(x, y, w, h);

              const idTag = b.tracking_id !== undefined ? ` #${b.tracking_id}` : '';
              const label = `${b.species}${idTag} ${(b.confidence * 100).toFixed(0)}%`;
              const tw = ctx.measureText(label).width + 10;
              const ly = Math.max(rect.y, y - 20);
              ctx.fillStyle = col;
              ctx.fillRect(x, ly, tw, 20);
              ctx.fillStyle = '#0f172a';
              ctx.fillText(label, x + 5, ly + 14);
              ctx.globalAlpha = 1.0;
            }
          }
        }
      }
      rafId = window.requestAnimationFrame(drawLoop);
    };

    rafId = window.requestAnimationFrame(drawLoop);
    return () => window.cancelAnimationFrame(rafId);
  }, [active, detectEnabled]);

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

      ctx.font = 'bold 14px monospace';
      for (const b of smoothedMapRef.current.values()) {
        const sx = c.width / Math.max(1, b.srcW);
        const sy = c.height / Math.max(1, b.srcH);
        const x = b.tx1 * sx;
        const y = b.ty1 * sy;
        const w = (b.tx2 - b.tx1) * sx;
        const h = (b.ty2 - b.ty1) * sy;
        const col = boxColor(b.species, alertLevelRef.current);
        ctx.strokeStyle = col;
        ctx.lineWidth = 3;
        ctx.strokeRect(x, y, w, h);
        const idTag = b.tracking_id !== undefined ? ` #${b.tracking_id}` : '';
        const label = `${b.species}${idTag} ${(b.confidence * 100).toFixed(0)}%`;
        const tw = ctx.measureText(label).width + 10;
        const ly = Math.max(0, y - 22);
        ctx.fillStyle = col;
        ctx.fillRect(x, ly, tw, 22);
        ctx.fillStyle = '#0f172a';
        ctx.fillText(label, x + 5, ly + 15);
      }
      return c.toDataURL('image/jpeg', 0.9);
    });
    return () => onRegisterSnapshotGetter(null);
  }, [active, onRegisterSnapshotGetter]);

  // Adaptive non-overlapping live detection -> ByteTrack -> threat analysis loop
  useEffect(() => {
    if (!active || paused || !detectEnabled) {
      if (active && !detectEnabled) {
        smoothedMapRef.current.clear();
        onDetections([], 0, 0);
      }
      return;
    }

    let cancelled = false;
    let timerId: number | undefined;
    let controller: AbortController | null = null;

    const runTick = async () => {
      if (cancelled) return;
      const vid = videoRef.current;
      const cap = captureRef.current;
      if (!vid || !cap || vid.readyState < 2 || !vid.videoWidth || inFlightRef.current) {
        timerId = window.setTimeout(() => void runTick(), 150);
        return;
      }

      inFlightRef.current = true;
      const maxW = fastMode ? 416 : 640;
      const jpegQ = fastMode ? 0.62 : 0.78;
      const targetW = Math.min(maxW, vid.videoWidth);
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
      let nextDelayMs = 200;
      try {
        const blob = await new Promise<Blob | null>((resolve) =>
          cap.toBlob((b) => resolve(b), 'image/jpeg', jpegQ)
        );
        if (!blob || cancelled) return;

        // Throttle DB persistence to every 3s while keeping tracking + threat checks on EVERY frame
        const shouldLogDb = t0 - lastDbLogMsRef.current > 3000;
        const fd = new FormData();
        fd.append('file', blob, 'webcam_frame.jpg');
        fd.append('confidence_threshold', String(confidence));
        fd.append('camera_id', 'browser_webcam');

        controller = new AbortController();
        const timeoutId = window.setTimeout(() => controller?.abort(), 8000);
        let res: {
          count: number;
          detections: WebcamDetection[];
          inference_ms?: number;
          alert_level?: 'GREEN' | 'YELLOW' | 'RED';
          threat_type?: string | null;
        };
        try {
          res = await apiFetch(
            `/detect?return_image=false&track=true&analyze_threats=true&log_db=${shouldLogDb ? 'true' : 'false'}`,
            { method: 'POST', body: fd, signal: controller.signal }
          );
        } finally {
          window.clearTimeout(timeoutId);
        }

        if (cancelled) return;
        failStreakRef.current = 0;
        const dets = Array.isArray(res.detections) ? res.detections : [];
        if (shouldLogDb && dets.length > 0) lastDbLogMsRef.current = t0;

        const now = performance.now();
        const elapsed = Math.max(1, Math.round(now - t0));
        const estFps = Number((1000 / Math.max(elapsed, 1)).toFixed(1));
        setLatencyMs(elapsed);
        setInferenceMs(Math.round(res.inference_ms || 0));
        setFps(estFps);
        setLastCount(dets.length);
        setNetState(elapsed > 1800 ? 'SLOW' : 'LIVE');
        setThreatLevel(res.alert_level || 'GREEN');
        setThreatType(res.threat_type || null);

        // Update smoothed tracks map matched by ByteTrack tracking_id (or species+index fallback)
        const map = smoothedMapRef.current;
        dets.forEach((d, idx) => {
          const key = d.tracking_id !== undefined ? `trk_${d.tracking_id}` : `sp_${d.species}_${idx}`;
          const prev = map.get(key);
          if (prev) {
            prev.tx1 = d.x1;
            prev.ty1 = d.y1;
            prev.tx2 = d.x2;
            prev.ty2 = d.y2;
            prev.srcW = targetW;
            prev.srcH = targetH;
            prev.confidence = d.confidence;
            prev.tracking_id = d.tracking_id;
            prev.species = d.species;
            prev.lastSeenMs = now;
          } else {
            map.set(key, {
              key,
              species: d.species,
              tracking_id: d.tracking_id,
              confidence: d.confidence,
              x1: d.x1,
              y1: d.y1,
              x2: d.x2,
              y2: d.y2,
              tx1: d.x1,
              ty1: d.y1,
              tx2: d.x2,
              ty2: d.y2,
              srcW: targetW,
              srcH: targetH,
              lastSeenMs: now,
            });
          }
        });

        latestDetectionsRef.current = dets;
        onDetections(dets, estFps, elapsed);

        // Adaptive pacing: fast cadence on quick LAN/local GPU, relaxed on CPU cloud hosts
        nextDelayMs = elapsed < 350 ? 80 : elapsed < 1000 ? 180 : 350;
      } catch {
        // Exponential backoff on 502/503/network failures so rebooting containers aren't hammered
        failStreakRef.current = Math.min(failStreakRef.current + 1, 5);
        setNetState(failStreakRef.current >= 2 ? 'OFFLINE' : 'SLOW');
        nextDelayMs = Math.min(12000, 1500 * Math.pow(2, failStreakRef.current - 1));
      } finally {
        controller = null;
        inFlightRef.current = false;
        if (!cancelled) {
          timerId = window.setTimeout(() => void runTick(), nextDelayMs);
        }
      }
    };

    timerId = window.setTimeout(() => void runTick(), 150);
    return () => {
      cancelled = true;
      controller?.abort();
      if (timerId !== undefined) window.clearTimeout(timerId);
    };
  }, [active, paused, detectEnabled, fastMode, confidence, onDetections]);

  function handleFlipFacing() {
    const next = facingMode === 'user' ? 'environment' : 'user';
    setFacingMode(next);
    setSelectedDeviceId('');
    localStorage.setItem(PREF_FACING_KEY, next);
    localStorage.removeItem(PREF_DEVICE_KEY);
    if (active) void startCamera({ facing: next, deviceId: '' });
  }

  const borderClass =
    threatLevel === 'RED'
      ? 'border-rose-500 ring-2 ring-rose-500/50'
      : threatLevel === 'YELLOW'
        ? 'border-amber-500'
        : 'border-border';

  return (
    <div className="space-y-3">
      <div className={`relative w-full aspect-video rounded-lg bg-black border overflow-hidden transition-colors ${borderClass}`}>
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
          <div className="absolute top-2 left-2 right-2 flex flex-wrap items-center gap-1.5 pointer-events-none">
            <Badge
              className={`text-white text-[10px] gap-1 ${
                netState === 'OFFLINE'
                  ? 'bg-rose-600/90'
                  : netState === 'SLOW'
                    ? 'bg-amber-600/90'
                    : 'bg-emerald-600/90'
              }`}
            >
              <ShieldCheck className="h-3 w-3" /> {netState === 'OFFLINE' ? 'BACKEND REBOOTING' : netState}
            </Badge>
            <Badge variant="outline" className="bg-black/75 text-[10px] font-mono-tech">
              {detectEnabled
                ? `${lastCount} det · ${fps} FPS · RTT ${latencyMs}ms (AI ${inferenceMs}ms)`
                : 'Preview Only'}
            </Badge>
            {detectEnabled && (
              <Badge
                variant={threatLevel === 'RED' ? 'destructive' : 'outline'}
                className={`ml-auto text-[10px] gap-1 ${
                  threatLevel === 'YELLOW'
                    ? 'bg-amber-500/20 border-amber-400 text-amber-200'
                    : threatLevel === 'GREEN'
                      ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
                      : ''
                }`}
              >
                {threatLevel === 'RED' && <ShieldAlert className="h-3 w-3 animate-pulse" />}
                {threatLevel === 'GREEN' ? 'THREAT: GREEN' : `${threatLevel}: ${threatType || 'alert'}`}
              </Badge>
            )}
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
          AI + Threat: {detectEnabled ? 'ON' : 'OFF'}
        </Button>

        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => setFastMode((f) => !f)}
          title="Fast mode sends 416px JPEGs for lower RAM & latency on hosted CPU servers"
        >
          {fastMode ? 'Fast 416p' : 'HQ 640p'}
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
