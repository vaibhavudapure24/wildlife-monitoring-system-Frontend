export interface GCSPathPoint {
  lat: number;
  lon: number;
  alt_m: number;
}

export interface GCSTelemetry {
  mode: 'SIMULATION' | 'HARDWARE';
  simulated: boolean;
  connected: boolean;
  telemetry_status: string;
  transport: 'simulation' | 'udp' | 'tcp' | 'serial';
  uri: string;
  heartbeat_age_s: number | null;
  armed: boolean;
  flight_mode: string;
  flight_status: string;
  flight_duration_s: number;
  gps: {
    lat: number | null;
    lon: number | null;
    satellites: number;
    fix_type: number;
    fix_label: string;
  };
  home: {
    lat: number;
    lon: number;
  };
  distance_from_home_m: number | null;
  altitude_m: number | null;
  relative_alt_m: number | null;
  ground_speed_mps: number;
  vertical_speed_mps: number;
  heading_deg: number;
  attitude: {
    roll_deg: number;
    pitch_deg: number;
    yaw_deg: number;
  };
  mission: {
    active: boolean;
    paused: boolean;
    waypoint_index: number;
    total_waypoints: number;
  };
  path: GCSPathPoint[];
  error?: string | null;
  timestamp: number;
}

export interface GCSBattery {
  spec: {
    chemistry: string;
    configuration: string;
    nominal_voltage_v: number;
    max_voltage_v: number;
    capacity_ah: number;
    capacity_mah: number;
    energy_wh: number;
  };
  source: string;
  simulated: boolean;
  voltage_v: number | null;
  percentage: number | null;
  current_a: number | null;
  power_w: number | null;
  remaining_capacity_ah: number | null;
  remaining_energy_wh: number | null;
  temperature_c: number | null;
  charging_status: string;
  cells_v: number[] | null;
  cell_telemetry_available: boolean;
  estimated_remaining_flight_min: number | null;
  warnings: {
    low_voltage_or_soc: boolean;
    critical_battery: boolean;
    high_temperature: boolean;
  };
}

export interface GCSSafetyConfig {
  hardware_control_enabled: boolean;
  min_altitude_m: number;
  max_altitude_m: number;
  max_distance_home_m: number;
  enforce_geofence: boolean;
  low_battery_pct: number;
  critical_battery_pct: number;
  high_temp_c: number;
  audio_alerts_enabled: boolean;
}

export interface GCSAlert {
  code: string;
  severity: 'info' | 'warning' | 'critical';
  title: string;
  message: string;
  audible: boolean;
  simulated: boolean;
  timestamp: number;
}

export interface GCSWaypoint {
  id?: number;
  seq: number;
  lat: number;
  lon: number;
  alt_m: number;
  speed_mps: number;
  action: 'WAYPOINT' | 'TAKEOFF' | 'LOITER' | 'RTL' | 'LAND';
  hold_seconds: number;
}

export interface GCSMission {
  id: number;
  name: string;
  status: string;
  is_simulated: boolean;
  rtl_on_complete: boolean;
  default_alt_m: number;
  default_speed_mps: number;
  total_distance_m: number;
  estimated_duration_s: number;
  active_waypoint_seq: number;
  created_at: string | null;
  waypoints: GCSWaypoint[];
}

export interface GCSStateSnapshot {
  telemetry: GCSTelemetry;
  battery: GCSBattery;
  safety: GCSSafetyConfig;
  alerts: GCSAlert[];
  mission_summary: GCSMission | null;
  wildlife_recent_count: number;
}

export interface GCSWildlifeResponse {
  total_wildlife_detections: number;
  species_breakdown: Array<{ species: string; count: number }>;
  date_breakdown: Array<{ date: string; count: number }>;
  detections: Array<{
    id: number;
    species: string;
    confidence: number;
    camera_id: string | null;
    gps_lat: number | null;
    gps_lon: number | null;
    gps_alt: number | null;
    bbox: number[];
    image_path: string | null;
    timestamp: string | null;
    simulated: boolean;
  }>;
  tracking_events: Array<{
    id: number;
    animal_id: number | null;
    tracking_id: number;
    speed_mps: number;
    distance_travelled_m: number;
    gps_lat: number | null;
    gps_lon: number | null;
    timestamp: string | null;
  }>;
}

export interface GCSLogsResponse {
  flights: Array<{
    id: number;
    flight_uid: string;
    mode: string;
    connection_uri: string;
    started_at: string | null;
    duration_s: number;
    max_altitude_m: number;
    wildlife_detections: number;
  }>;
  commands: Array<{
    id: number;
    command: string;
    operator: string;
    execution_mode: string;
    accepted: boolean;
    ack_message: string;
    timestamp: string | null;
  }>;
}

export interface ROS2DiagnosticsResponse {
  source: string;
  rosbridge_connected: boolean;
  rosbridge_uri?: string;
  roslibpy_installed?: boolean;
  status: string;
  dds_ok: boolean;
  fc_connected: boolean;
  gps_ok: boolean;
  camera_ok: boolean;
  battery_ok: boolean;
  ai_inference_ok: boolean;
  enu_frame: {
    east_m: number;
    north_m: number;
    up_m: number;
    method: string;
  };
  tf_frames: string[];
  nodes: string[];
  topics: Record<string, { hz: number; delay_ms?: number }>;
  last_error?: string;
  timestamp: number;
}
