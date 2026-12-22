import { apiFetch, getWsUrl, resolveAssetUrl, resolveAuthorizedUrl } from '@/lib/api';
import type {
  GCSLogsResponse,
  GCSMission,
  GCSSafetyConfig,
  GCSStateSnapshot,
  GCSWaypoint,
  GCSWildlifeResponse,
  ROS2DiagnosticsResponse,
} from './types';

export { getWsUrl, resolveAssetUrl, resolveAuthorizedUrl };

export const gcsApi = {
  getState: () => apiFetch<GCSStateSnapshot>('/gcs/state'),

  connect: (payload: { transport: 'simulation' | 'udp' | 'tcp' | 'serial'; uri?: string; baud?: number }) =>
    apiFetch<{ status: string; mode: string; uri: string }>('/gcs/connect', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  disconnect: () => apiFetch<{ status: string }>('/gcs/disconnect', { method: 'POST' }),

  sendCommand: (payload: {
    command: string;
    confirmed: boolean;
    altitude_m?: number;
    flight_mode?: string;
    allow_simulation_execution?: boolean;
  }) =>
    apiFetch<{
      accepted: boolean;
      command: string;
      execution_mode: string;
      real_hardware_commanded: boolean;
      ack_message: string;
    }>('/gcs/command', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateSafety: (payload: Partial<GCSSafetyConfig>) =>
    apiFetch<{ status: string; safety: GCSSafetyConfig }>('/gcs/safety', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  listMissions: () => apiFetch<{ count: number; missions: GCSMission[] }>('/gcs/missions'),

  uploadMission: (payload: {
    name: string;
    rtl_on_complete: boolean;
    default_alt_m: number;
    default_speed_mps: number;
    waypoints: GCSWaypoint[];
  }) =>
    apiFetch<{ status: string; mode: string; message: string; mission: GCSMission }>('/gcs/mission/upload', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  startMission: (id: number) =>
    apiFetch<{ status: string; ack_message: string; mission: GCSMission }>(`/gcs/mission/${id}/start`, {
      method: 'POST',
    }),

  pauseMission: (id: number) =>
    apiFetch<{ status: string; ack_message: string }>(`/gcs/mission/${id}/pause`, { method: 'POST' }),

  getWildlife: (limit = 100) => apiFetch<GCSWildlifeResponse>(`/gcs/wildlife?limit=${limit}`),

  simulateWildlife: (payload: { species: string; confidence: number; count: number }) =>
    apiFetch<{ status: string; simulated: boolean }>('/gcs/wildlife/simulate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  setSimFault: (fault: string | null) =>
    apiFetch<{ status: string; active_fault: string | null }>('/gcs/simulator/fault', {
      method: 'POST',
      body: JSON.stringify({ fault }),
    }),

  getLogs: () => apiFetch<GCSLogsResponse>('/gcs/logs'),

  exportReport: (report_type: 'daily' | 'weekly' | 'monthly', report_format: 'csv' | 'pdf') =>
    apiFetch<{ id: number; report_type: string; format: string; file_path: string }>('/report', {
      method: 'POST',
      body: JSON.stringify({ report_type, report_format }),
    }),

  getROS2Diagnostics: () => apiFetch<ROS2DiagnosticsResponse>('/gcs/ros2/diagnostics'),

  connectROS2: (host: string, port: number) =>
    apiFetch<{ rosbridge_connected: boolean; rosbridge_uri: string }>('/gcs/ros2/connect', {
      method: 'POST',
      body: JSON.stringify({ host, port }),
    }),

  disconnectROS2: () => apiFetch<{ status: string }>('/gcs/ros2/disconnect', { method: 'POST' }),

  georeferenceBbox: (payload: { bbox: number[]; image_width: number; image_height: number; gimbal_pitch_deg: number }) =>
    apiFetch<{
      uav_gps: { lat: number; lon: number; alt_m: number };
      ground_gps: {
        target_lat: number;
        target_lon: number;
        north_offset_m: number;
        east_offset_m: number;
        ground_distance_m: number;
        slant_range_m: number;
      };
    }>('/gcs/georeference', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};
