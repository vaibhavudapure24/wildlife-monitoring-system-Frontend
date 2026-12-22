import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Plus, Settings, Save } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { CameraInfo } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { useAppStore } from '@/store/useAppStore';

interface SettingsRes {
  detection: {
    model_type: string;
    confidence_threshold: number;
    iou_threshold: number;
  };
  bms_thresholds: {
    ovp_v: number;
    uvp_v: number;
    ocp_a: number;
    otp_c: number;
    imbalance_v: number;
  };
}

export function SettingsPage() {
  const { apiUrl, setApiUrl, apiKey, setApiKey, theme, setTheme, pushToast } = useAppStore();
  const [urlInput, setUrlInput] = useState(apiUrl);
  const [keyInput, setKeyInput] = useState(apiKey);
  const [conf, setConf] = useState(0.5);
  const [iou, setIou] = useState(0.4);

  const [camId, setCamId] = useState('');
  const [camName, setCamName] = useState('');
  const [camType, setCamType] = useState('rtsp');
  const [camUrl, setCamUrl] = useState('');

  const settingsQuery = useQuery<SettingsRes>({
    queryKey: ['settings', apiUrl],
    queryFn: () => apiFetch('/settings'),
    retry: 1,
  });

  const camerasQuery = useQuery<{ cameras: CameraInfo[] }>({
    queryKey: ['settings-cameras', apiUrl],
    queryFn: () => apiFetch('/cameras'),
    retry: 1,
  });

  useEffect(() => {
    if (settingsQuery.data?.detection) {
      setConf(settingsQuery.data.detection.confidence_threshold);
      setIou(settingsQuery.data.detection.iou_threshold);
    }
  }, [settingsQuery.data]);

  function saveConnection() {
    setApiUrl(urlInput);
    setApiKey(keyInput);
    apiFetch<{ authenticated: boolean }>('/auth/verify')
      .then(() => {
        pushToast({ title: 'Connected & API Key verified', description: urlInput, variant: 'success' });
      })
      .catch((err) => {
        pushToast({
          title: 'Connection saved, auth check failed',
          description: (err as Error).message,
          variant: 'destructive',
        });
      });
  }

  async function saveDetectionThresholds() {
    try {
      await apiFetch('/settings', {
        method: 'PUT',
        body: JSON.stringify({ detection: { confidence_threshold: conf, iou_threshold: iou } }),
      });
      pushToast({ title: 'Detection thresholds saved', variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Failed to save', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function registerCamera(e: React.FormEvent) {
    e.preventDefault();
    if (!camId || !camName || !camUrl) return;
    try {
      await apiFetch('/cameras', {
        method: 'POST',
        body: JSON.stringify({
          camera_id: camId,
          name: camName,
          camera_type: camType,
          url: camUrl,
        }),
      });
      setCamId('');
      setCamName('');
      setCamUrl('');
      await camerasQuery.refetch();
      pushToast({ title: 'Camera registered', variant: 'success' });
    } catch (err) {
      pushToast({ title: 'Failed to register camera', description: (err as Error).message, variant: 'destructive' });
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold flex items-center gap-2">
          <Settings className="h-5 w-5 text-emerald-400" /> Settings
        </h1>
        <p className="text-xs text-muted-foreground">
          Configure backend API URL, theme, detection thresholds, and camera sources
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="glass-card">
          <CardHeader>
            <CardTitle>Backend Connection &amp; Appearance</CardTitle>
            <CardDescription>Point this Vercel frontend to your local or cloud GPU backend</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div>
              <label className="text-muted-foreground block mb-1">FastAPI Backend URL</label>
              <input value={urlInput} onChange={(e) => setUrlInput(e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono-tech" />
            </div>
            <div>
              <label className="text-muted-foreground block mb-1">API Key (X-API-Key)</label>
              <input type="password" value={keyInput} onChange={(e) => setKeyInput(e.target.value)} className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono-tech" />
            </div>
            <div className="flex items-center justify-between pt-2">
              <span>Theme Preference</span>
              <div className="flex gap-2">
                <Button size="sm" variant={theme === 'dark' ? 'default' : 'outline'} onClick={() => setTheme('dark')}>Dark</Button>
                <Button size="sm" variant={theme === 'light' ? 'default' : 'outline'} onClick={() => setTheme('light')}>Light</Button>
              </div>
            </div>
            <Button onClick={saveConnection} className="w-full">
              <Save className="h-3.5 w-3.5" /> Save Connection
            </Button>
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader>
            <CardTitle>Detection Thresholds</CardTitle>
            <CardDescription>Active runtime thresholds for YOLO inference</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div>
              <label className="text-muted-foreground block mb-1">Confidence Threshold: {conf.toFixed(2)}</label>
              <input type="range" min={0.1} max={0.95} step={0.05} value={conf} onChange={(e) => setConf(Number(e.target.value))} className="w-full accent-emerald-500" />
            </div>
            <div>
              <label className="text-muted-foreground block mb-1">NMS IoU Threshold: {iou.toFixed(2)}</label>
              <input type="range" min={0.1} max={0.95} step={0.05} value={iou} onChange={(e) => setIou(Number(e.target.value))} className="w-full accent-emerald-500" />
            </div>
            <Button onClick={saveDetectionThresholds} className="w-full">Apply Thresholds</Button>
          </CardContent>
        </Card>
      </div>

      {/* Camera Configuration */}
      <Card className="glass-card">
        <CardHeader>
          <CardTitle>Cameras &amp; Video Sources</CardTitle>
          <CardDescription>Register USB, RTSP, IP, or Drone video streams</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={registerCamera} className="grid grid-cols-1 sm:grid-cols-5 gap-2 text-xs">
            <input value={camId} onChange={(e) => setCamId(e.target.value)} placeholder="cam_east" className="rounded-lg border border-border bg-background px-2.5 py-2 font-mono-tech" />
            <input value={camName} onChange={(e) => setCamName(e.target.value)} placeholder="East Sector Cam" className="rounded-lg border border-border bg-background px-2.5 py-2" />
            <select value={camType} onChange={(e) => setCamType(e.target.value)} className="rounded-lg border border-border bg-background px-2.5 py-2">
              <option value="rtsp">RTSP</option>
              <option value="usb">USB</option>
              <option value="ip">IP Camera</option>
              <option value="drone">Drone</option>
            </select>
            <input value={camUrl} onChange={(e) => setCamUrl(e.target.value)} placeholder="rtsp://... or 0" className="rounded-lg border border-border bg-background px-2.5 py-2 font-mono-tech" />
            <Button type="submit" size="sm"><Plus className="h-3.5 w-3.5" /> Add Camera</Button>
          </form>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
            {(camerasQuery.data?.cameras ?? []).map((c) => (
              <div key={c.camera_id} className="rounded-lg border border-border/70 p-3">
                <div className="font-semibold">{c.name}</div>
                <div className="text-[11px] font-mono-tech text-muted-foreground truncate mt-0.5">{c.camera_type} · {c.url}</div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
