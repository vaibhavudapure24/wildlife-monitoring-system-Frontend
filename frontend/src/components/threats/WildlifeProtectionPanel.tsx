import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Mail,
  MapPin,
  ShieldAlert,
  ShieldCheck,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import { apiFetch, getWsUrl, resolveAuthorizedUrl } from '@/lib/api';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { formatTimeAgo } from '@/lib/utils';
import { useAppStore } from '@/store/useAppStore';

export interface ThreatIncidentItem {
  id: number;
  incident_id: string;
  timestamp: string;
  alert_level: 'GREEN' | 'YELLOW' | 'RED';
  threat_type: string;
  animal_species: string;
  confidence_score: number;
  screenshot_path?: string | null;
  pre_incident_path?: string | null;
  post_incident_path?: string | null;
  video_clip_path?: string | null;
  screenshot_url?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  tracking_ids: {
    person_ids?: number[];
    animal_ids?: number[];
    confirmed_frames?: number;
  };
  description?: string | null;
  camera_id?: string | null;
  email_status: string;
  email_error?: string | null;
  incident_status: 'OPEN' | 'REVIEWED' | 'FALSE_ALARM' | 'ESCALATED';
  reviewed_by?: string | null;
  reviewed_at?: string | null;
}

export interface ThreatStatusResponse {
  alert_level: 'GREEN' | 'YELLOW' | 'RED';
  status_description: string;
  total_incidents: number;
  critical_incidents: number;
  open_incidents: number;
  emails_sent: number;
  alert_recipient: string;
  smtp_configured: boolean;
  recent_incidents: ThreatIncidentItem[];
  timestamp: string;
}

function playCriticalAlarmTone() {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const notes = [880, 660, 880];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.14, ctx.currentTime + idx * 0.18);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + idx * 0.18 + 0.16);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + idx * 0.18);
      osc.stop(ctx.currentTime + idx * 0.18 + 0.17);
    });
  } catch {
    // Browser autoplay policies may block sound prior to user gesture
  }
}

export function WildlifeProtectionPanel() {
  const apiUrl = useAppStore((s) => s.apiUrl);
  const pushToast = useAppStore((s) => s.pushToast);
  const queryClient = useQueryClient();

  const [soundEnabled, setSoundEnabled] = useState(true);
  const [selectedIncident, setSelectedIncident] = useState<ThreatIncidentItem | null>(null);
  const [testingEmail, setTestingEmail] = useState(false);
  const [showSmtpSetup, setShowSmtpSetup] = useState(false);
  const [smtpUser, setSmtpUser] = useState('');
  const [smtpPassword, setSmtpPassword] = useState('');
  const [recipientEmail, setRecipientEmail] = useState('vaibhavudapure16@gmail.com');
  const [savingSmtp, setSavingSmtp] = useState(false);
  const lastCriticalIdRef = useRef<string | null>(null);

  const statusQuery = useQuery<ThreatStatusResponse>({
    queryKey: ['threats-status', apiUrl],
    queryFn: () => apiFetch<ThreatStatusResponse>('/threats/status'),
    refetchInterval: 4000,
    retry: 1,
  });

  const data = statusQuery.data;
  const level = data?.alert_level ?? 'GREEN';
  const incidents = data?.recent_incidents ?? [];

  // Trigger audio alarm once for newly observed RED critical incident
  useEffect(() => {
    const latestRed = incidents.find((i) => i.alert_level === 'RED' && i.incident_status === 'OPEN');
    if (latestRed && latestRed.incident_id !== lastCriticalIdRef.current) {
      if (lastCriticalIdRef.current !== null && soundEnabled) {
        playCriticalAlarmTone();
      }
      lastCriticalIdRef.current = latestRed.incident_id;
    }
  }, [incidents, soundEnabled]);

  // Listen on existing /ws/detections WebSocket for real-time wildlife_threat broadcasts
  useEffect(() => {
    const wsUrl = getWsUrl('/ws/detections');
    if (!wsUrl) return;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === 'wildlife_threat' && msg.incident) {
            void queryClient.invalidateQueries({ queryKey: ['threats-status'] });
            if (msg.alert_level === 'RED') {
              if (soundEnabled) playCriticalAlarmTone();
              pushToast({
                title: `CRITICAL THREAT: ${msg.incident.threat_type}`,
                description: `${msg.incident.animal_species} (${Math.round(msg.incident.confidence_score * 100)}%) — Screenshot saved`,
                variant: 'destructive',
              });
            }
          }
        } catch {
          // ignore malformed frames
        }
      };
    } catch {
      // ignore ws errors
    }
    return () => {
      try {
        ws?.close();
      } catch {
        // ignore
      }
    };
  }, [apiUrl, soundEnabled, queryClient, pushToast]);

  async function handleReview(incidentId: string, incidentStatus: 'REVIEWED' | 'FALSE_ALARM') {
    try {
      await apiFetch(`/threats/incidents/${incidentId}/review`, {
        method: 'POST',
        body: JSON.stringify({ incident_status: incidentStatus }),
      });
      await queryClient.invalidateQueries({ queryKey: ['threats-status'] });
      pushToast({ title: `Incident ${incidentId} marked ${incidentStatus}`, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Update failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function handleTestEmail() {
    if (!data?.smtp_configured) {
      setShowSmtpSetup(true);
      pushToast({
        title: 'Enter Gmail SMTP credentials below',
        description: 'Add your sender Gmail & 16-char App Password to enable email delivery.',
        variant: 'warning',
      });
      return;
    }
    setTestingEmail(true);
    try {
      const res = await apiFetch<{ sent: boolean; recipient: string; error?: string | null }>('/threats/test-email', {
        method: 'POST',
      });
      if (!res.sent) setShowSmtpSetup(true);
      pushToast({
        title: res.sent ? `Test threat alert sent to ${res.recipient}` : 'SMTP delivery warning',
        description: res.sent ? 'Check your inbox.' : res.error || 'Configure SMTP_USER & SMTP_PASSWORD in backend/.env',
        variant: res.sent ? 'success' : 'warning',
      });
    } catch (e) {
      pushToast({ title: 'Test email failed', description: (e as Error).message, variant: 'destructive' });
    } finally {
      setTestingEmail(false);
    }
  }

  async function handleSaveSmtp() {
    if (!smtpUser.trim() || !smtpPassword.trim()) return;
    setSavingSmtp(true);
    try {
      const res = await apiFetch<{ smtp_configured: boolean; sent: boolean; recipient: string; error?: string | null }>(
        '/threats/config-smtp',
        {
          method: 'POST',
          body: JSON.stringify({
            smtp_user: smtpUser.trim(),
            smtp_password: smtpPassword.trim(),
            recipient_email: recipientEmail.trim() || 'vaibhavudapure16@gmail.com',
            persist_to_env: true,
            send_test: true,
          }),
        }
      );
      setSmtpPassword('');
      await queryClient.invalidateQueries({ queryKey: ['threats-status'] });
      if (res.sent) {
        setShowSmtpSetup(false);
        pushToast({
          title: `Gmail SMTP connected & test sent to ${res.recipient}`,
          description: 'Credentials saved securely in backend/.env only.',
          variant: 'success',
        });
      } else {
        pushToast({
          title: 'Credentials saved, but SMTP test failed',
          description: res.error || 'Use a 16-char Google App Password (myaccount.google.com/apppasswords).',
          variant: 'warning',
        });
      }
    } catch (e) {
      pushToast({ title: 'Failed to save SMTP config', description: (e as Error).message, variant: 'destructive' });
    } finally {
      setSavingSmtp(false);
    }
  }

  const bannerClasses =
    level === 'RED'
      ? 'border-rose-500/70 bg-rose-500/15 text-rose-200'
      : level === 'YELLOW'
        ? 'border-amber-500/70 bg-amber-500/15 text-amber-200'
        : 'border-emerald-500/50 bg-emerald-500/10 text-emerald-200';

  return (
    <Card className="border-slate-700/80">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              {level === 'RED' ? (
                <ShieldAlert className="h-5 w-5 text-rose-400 animate-pulse" />
              ) : level === 'YELLOW' ? (
                <AlertTriangle className="h-5 w-5 text-amber-400" />
              ) : (
                <ShieldCheck className="h-5 w-5 text-emerald-400" />
              )}
              <span>Wildlife Protection &amp; Threat Monitoring</span>
              <Badge
                variant={level === 'RED' ? 'destructive' : level === 'YELLOW' ? 'outline' : 'default'}
                className={level === 'YELLOW' ? 'border-amber-400 text-amber-300' : ''}
              >
                {level}
              </Badge>
            </CardTitle>
            <CardDescription className="mt-1">
              Multi-frame human-animal threat detection, automatic screenshot evidence &amp; email alerts to{' '}
              <span className="font-mono-tech text-slate-300">{data?.alert_recipient ?? 'vaibhavudapure16@gmail.com'}</span>
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setSoundEnabled((s) => !s)}
              title="Toggle critical siren sound"
            >
              {soundEnabled ? <Volume2 className="h-3.5 w-3.5 mr-1 text-emerald-400" /> : <VolumeX className="h-3.5 w-3.5 mr-1 text-slate-400" />}
              {soundEnabled ? 'Sound On' : 'Muted'}
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => setShowSmtpSetup((s) => !s)}>
              <Mail className="h-3.5 w-3.5 mr-1" />
              SMTP Setup
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => void handleTestEmail()} disabled={testingEmail}>
              <Mail className="h-3.5 w-3.5 mr-1" />
              {testingEmail ? 'Sending...' : 'Test Email'}
            </Button>
            <a
              href={resolveAuthorizedUrl('/threats/export?format=csv')}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              CSV
            </a>
            <a
              href={resolveAuthorizedUrl('/threats/export?format=pdf')}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              PDF
            </a>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {/* Status Banner */}
        <div className={`rounded-xl border px-3.5 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2 ${bannerClasses}`}>
          <div>
            <span className="font-bold uppercase tracking-wide mr-2">
              {level === 'RED'
                ? 'RED ALERT — Attack / Hunting Threat:'
                : level === 'YELLOW'
                  ? 'YELLOW — Suspicious Activity:'
                  : 'GREEN — Perimeter Clear:'}
            </span>
            <span>{data?.status_description || 'No threat detected.'}</span>
          </div>
          <button
            type="button"
            onClick={() => setShowSmtpSetup((s) => !s)}
            className="font-mono-tech text-[11px] underline hover:opacity-100 opacity-90"
          >
            SMTP: {data?.smtp_configured ? 'Configured' : 'Not Configured — Click to Set Up'}
          </button>
        </div>

        {(showSmtpSetup || data?.smtp_configured === false) && (
          <div className="rounded-xl border border-slate-700 bg-slate-900/80 p-3.5 space-y-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-semibold text-emerald-300">
                Configure Gmail SMTP Alerts (Saved to Backend `.env` Only)
              </div>
              {showSmtpSetup && (
                <button type="button" onClick={() => setShowSmtpSetup(false)} className="text-[11px] text-slate-400 hover:text-slate-200">
                  Hide
                </button>
              )}
            </div>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
              <input
                type="email"
                name="threat_smtp_sender_email"
                autoComplete="off"
                value={smtpUser}
                onChange={(e) => setSmtpUser(e.target.value)}
                placeholder="Sender Gmail (your_email@gmail.com)"
                className="rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
              />
              <input
                type="password"
                name="threat_smtp_app_password"
                autoComplete="new-password"
                value={smtpPassword}
                onChange={(e) => setSmtpPassword(e.target.value)}
                placeholder="16-char Gmail App Password"
                className="rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs font-mono-tech text-slate-100"
              />
              <input
                type="email"
                name="threat_smtp_recipient_email"
                autoComplete="off"
                value={recipientEmail}
                onChange={(e) => setRecipientEmail(e.target.value)}
                placeholder="Alert Recipient"
                className="rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
              />
              <Button
                type="button"
                size="sm"
                onClick={() => void handleSaveSmtp()}
                disabled={savingSmtp || !smtpUser.trim() || !smtpPassword.trim()}
              >
                {savingSmtp ? 'Sending Test...' : 'Save & Send Test Email'}
              </Button>
            </div>
            <div className="text-[11px] text-slate-400">
              Use a Google <strong>App Password</strong> (not your regular Gmail login): Google Account → Security → 2-Step Verification → App passwords.
            </div>
          </div>
        )}

        {/* KPI Row */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
            <div className="text-[11px] text-slate-400">Live Status</div>
            <div className="font-display text-lg font-bold mt-0.5">{level}</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
            <div className="text-[11px] text-slate-400">Total Incidents</div>
            <div className="font-display text-lg font-bold mt-0.5">{data?.total_incidents ?? 0}</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
            <div className="text-[11px] text-slate-400">Critical (RED)</div>
            <div className="font-display text-lg font-bold text-rose-400 mt-0.5">{data?.critical_incidents ?? 0}</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
            <div className="text-[11px] text-slate-400">Emails Dispatched</div>
            <div className="font-display text-lg font-bold text-emerald-400 mt-0.5">{data?.emails_sent ?? 0}</div>
          </div>
        </div>

        {/* Recent Incidents Table */}
        {incidents.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-800 p-4 text-center text-xs text-slate-400">
            No threat incidents recorded yet. Live camera feeds and uploaded videos are continuously screened.
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-900/90 text-slate-400 uppercase text-[10px]">
                <tr>
                  <th className="px-3 py-2">Evidence</th>
                  <th className="px-3 py-2">Incident / Level</th>
                  <th className="px-3 py-2">Threat &amp; Species</th>
                  <th className="px-3 py-2">GPS &amp; Time</th>
                  <th className="px-3 py-2">Email</th>
                  <th className="px-3 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {incidents.slice(0, 8).map((inc) => (
                  <tr key={inc.incident_id} className="hover:bg-slate-900/50">
                    <td className="px-3 py-2">
                      {inc.screenshot_url ? (
                        <button
                          type="button"
                          onClick={() => setSelectedIncident(inc)}
                          className="block w-16 h-11 rounded border border-slate-700 overflow-hidden bg-black hover:border-emerald-400"
                        >
                          <img
                            src={resolveAuthorizedUrl(inc.screenshot_url)}
                            alt={inc.incident_id}
                            className="w-full h-full object-cover"
                          />
                        </button>
                      ) : (
                        <span className="text-[10px] text-slate-500">N/A</span>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <div className="font-mono-tech font-semibold text-slate-200">{inc.incident_id}</div>
                      <div className="flex items-center gap-1 mt-1">
                        <Badge
                          variant={inc.alert_level === 'RED' ? 'destructive' : 'outline'}
                          className="text-[10px] py-0 px-1.5"
                        >
                          {inc.alert_level}
                        </Badge>
                        <Badge variant="outline" className="text-[10px] py-0 px-1.5">
                          {inc.incident_status}
                        </Badge>
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      <div className="font-medium text-slate-100">{inc.threat_type.replace(/_/g, ' ')}</div>
                      <div className="text-[11px] text-slate-400">
                        {inc.animal_species} · {Math.round(inc.confidence_score * 100)}%
                      </div>
                    </td>
                    <td className="px-3 py-2 font-mono-tech text-[11px]">
                      {inc.latitude != null && inc.longitude != null ? (
                        <a
                          href={`https://maps.google.com/?q=${inc.latitude},${inc.longitude}`}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-sky-400 hover:underline"
                        >
                          <MapPin className="h-3 w-3" />
                          {inc.latitude.toFixed(4)}, {inc.longitude.toFixed(4)}
                        </a>
                      ) : (
                        <span className="text-slate-500">No GPS</span>
                      )}
                      <div className="text-[10px] text-slate-400">{formatTimeAgo(inc.timestamp)}</div>
                    </td>
                    <td className="px-3 py-2">
                      <Badge variant="outline" className="text-[10px]">
                        {inc.email_status}
                      </Badge>
                    </td>
                    <td className="px-3 py-2 text-right space-x-1 whitespace-nowrap">
                      {inc.screenshot_url && (
                        <a
                          href={resolveAuthorizedUrl(`${inc.screenshot_url}?download=true`)}
                          className="inline-flex items-center rounded border border-slate-700 p-1 hover:bg-slate-800"
                          title="Download Screenshot"
                        >
                          <Download className="h-3.5 w-3.5" />
                        </a>
                      )}
                      {inc.incident_status === 'OPEN' && (
                        <>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            className="h-7 px-2 text-[11px]"
                            onClick={() => void handleReview(inc.incident_id, 'REVIEWED')}
                          >
                            <CheckCircle2 className="h-3 w-3 mr-1 text-emerald-400" />
                            Review
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            className="h-7 px-2 text-[11px]"
                            onClick={() => void handleReview(inc.incident_id, 'FALSE_ALARM')}
                          >
                            Dismiss
                          </Button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Screenshot Lightbox Modal */}
        {selectedIncident && selectedIncident.screenshot_url && (
          <div className="fixed inset-0 z-[1400] bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
            <div className="bg-slate-950 border border-slate-700 rounded-xl max-w-3xl w-full overflow-hidden shadow-2xl">
              <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
                <div className="text-sm font-semibold">
                  {selectedIncident.incident_id} — {selectedIncident.threat_type.replace(/_/g, ' ')}
                </div>
                <button type="button" onClick={() => setSelectedIncident(null)} className="p-1 hover:bg-slate-800 rounded">
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="p-4 space-y-3">
                <img
                  src={resolveAuthorizedUrl(selectedIncident.screenshot_url)}
                  alt={selectedIncident.incident_id}
                  className="w-full max-h-[60vh] object-contain rounded-lg border border-slate-800 bg-black"
                />
                <div className="text-xs text-slate-300">{selectedIncident.description}</div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
                  <span>
                    Species: <strong className="text-slate-200">{selectedIncident.animal_species}</strong> | Tracking:{' '}
                    <code>{JSON.stringify(selectedIncident.tracking_ids)}</code>
                  </span>
                  <div className="flex gap-2">
                    <a
                      href={resolveAuthorizedUrl(`${selectedIncident.screenshot_url}?download=true`)}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 hover:bg-slate-800 text-slate-200"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Download Image
                    </a>
                    {selectedIncident.video_clip_path && (
                      <a
                        href={resolveAuthorizedUrl(`${selectedIncident.screenshot_url}?kind=clip&download=true`)}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 hover:bg-slate-800 text-slate-200"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                        Download Clip
                      </a>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
