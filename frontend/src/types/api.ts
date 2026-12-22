export interface BMSPackSpec {
  chemistry: string;
  cell_count_series: number;
  cell_count_parallel: number;
  total_cells: number;
  cell_model: string;
  nominal_voltage_v: number;
  max_voltage_v: number;
  capacity_mah: number;
  energy_wh: number;
  continuous_current_a: number;
  afe_ic: string;
  fuel_gauge_ic: string;
  mcu: string;
}

export interface BMSThresholds {
  ovp_v: number;
  uvp_v: number;
  ocp_a: number;
  otp_c: number;
  imbalance_v: number;
}

export interface BMSSnapshot {
  connected: boolean;
  source: 'hardware' | 'simulator' | 'disconnected';
  is_simulated: boolean;
  device_id: string | null;
  timestamp: number;
  pack_spec: BMSPackSpec;
  pack?: {
    voltage_v: number;
    current_a: number;
    power_w: number;
    soc_pct: number;
    soh_pct: number;
  };
  cells_v?: number[];
  cell_delta_v?: number;
  balancing_channels?: boolean[];
  temperatures_c?: Record<string, number>;
  protections?: {
    ovp: boolean;
    uvp: boolean;
    ocp: boolean;
    otp: boolean;
    imbalance: boolean;
  };
  thresholds: BMSThresholds;
  flight_estimate?: {
    remaining_min: number;
    rth_reserve_min: number;
    rth_warning: boolean;
  };
  drone?: {
    latitude: number;
    longitude: number;
    altitude_m?: number;
    relative_alt_m?: number;
    heading_deg?: number;
    ground_speed_mps?: number;
    battery_pct?: number;
    flight_mode?: string;
    last_heartbeat?: number;
  };
  message?: string;
}

export interface BMSHistoryPoint {
  timestamp: number;
  voltage_v: number;
  current_a: number;
  power_w: number;
  soc_pct: number;
  max_temp_c: number;
  is_simulated: boolean;
}

export interface DetectionRecord {
  id: number;
  species: string;
  confidence: number;
  camera_id: string | null;
  gps_lat: number | null;
  gps_lon: number | null;
  timestamp: string;
  bbox?: number[];
  image_path?: string | null;
}

export interface AlertRecord {
  id: number;
  animal_id?: number | null;
  alert_type: string;
  severity: string;
  message: string;
  camera_id: string | null;
  zone_name: string | null;
  gps_lat?: number | null;
  gps_lon?: number | null;
  acknowledged: boolean;
  timestamp: string;
}

export interface OverviewResponse {
  kpis: {
    animals_today: number;
    total_animals_registered: number;
    species_count: number;
    total_detections: number;
    active_alerts: number;
    critical_alerts: number;
    active_cameras: number;
    system_health: string;
  };
  species_counts: Record<string, number>;
  bms: BMSSnapshot;
  recent_detections: DetectionRecord[];
  recent_alerts: AlertRecord[];
}

export interface AnimalSummary {
  id: number;
  track_uid: string;
  species: string;
  rfid_tag: string | null;
  estimated_age: string | null;
  estimated_sex: string | null;
  active: boolean;
  detection_count: number;
  first_seen: string;
  last_seen: string;
  latest_health: {
    activity_level: number;
    stress_index: number;
    injury_risk_score: number;
  } | null;
}

export interface CameraInfo {
  camera_id: string;
  name: string;
  url: string;
  camera_type: string;
  fps: number;
  active: boolean;
  gps_lat?: number | null;
  gps_lon?: number | null;
}

export interface SystemModuleStatus {
  id: string;
  name: string;
  status: 'implemented' | 'degraded' | 'planned';
  healthy: boolean;
  details: string;
}

export interface SystemStatusResponse {
  database_connected: boolean;
  compute_device: string;
  bms_source: string;
  modules: SystemModuleStatus[];
}

export interface MediaItem {
  id: string;
  media_type: 'image' | 'video' | string;
  url: string;
  filename: string;
  caption: string;
  timestamp: string;
}

export interface ReportItem {
  id: number;
  report_type: string;
  report_format: string;
  file_path: string;
  summary: string;
  generated_at: string;
  download_url?: string;
}

export interface EvidenceItem {
  evidence_id: string;
  source_type: 'detection' | 'alert' | 'snapshot' | 'video' | string;
  media_type: 'image' | 'video' | 'log' | string;
  title: string;
  species?: string | null;
  confidence?: number | null;
  severity?: string | null;
  message?: string | null;
  camera_id?: string | null;
  zone_name?: string | null;
  bbox?: number[] | null;
  gps_lat?: number | null;
  gps_lon?: number | null;
  acknowledged?: boolean;
  url?: string | null;
  filename: string;
  record_id?: number;
  timestamp: string;
}

export interface EvidenceResponse {
  count: number;
  summary: {
    total: number;
    detections: number;
    alerts: number;
    snapshots: number;
    videos: number;
  };
  evidence: EvidenceItem[];
}

export interface RecordsOverviewResponse {
  counts: {
    animals: number;
    detections: number;
    tracking_events: number;
    behaviors: number;
    health_records: number;
    anomalies: number;
    alerts: number;
    battery_telemetry: number;
    jobs: number;
    reports: number;
  };
  jobs: Array<{
    id: string;
    job_type: string;
    status: string;
    filename: string | null;
    progress_pct: number;
    error_message: string | null;
    created_at: string;
  }>;
}
