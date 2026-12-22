import {
  Activity,
  BarChart3,
  BatteryCharging,
  Bell,
  Compass,
  Cpu,
  Database,
  FileText,
  FlaskConical,
  GraduationCap,
  Image as ImageIcon,
  LayoutDashboard,
  Map as MapIcon,
  PawPrint,
  Settings,
  ShieldCheck,
  Video,
} from 'lucide-react';

export interface NavItem {
  path: string;
  label: string;
  shortLabel: string;
  icon: typeof LayoutDashboard;
  keywords: string[];
}

export const NAV_ITEMS: NavItem[] = [
  { path: '/', label: 'Command Center', shortLabel: 'Command', icon: LayoutDashboard, keywords: ['home', 'overview', 'kpi'] },
  { path: '/gcs', label: 'Ground Control (GCS)', shortLabel: 'GCS', icon: Compass, keywords: ['uav', 'drone', 'mavlink', 'mission', 'hud', 'autopilot', 'flight'] },
  { path: '/live', label: 'Live Monitoring', shortLabel: 'Live', icon: Video, keywords: ['camera', 'usb', 'rtsp', 'stream', 'yolo'] },
  { path: '/bms', label: 'Drone & Battery (BMS)', shortLabel: 'BMS', icon: BatteryCharging, keywords: ['esp32', 'bq76930', 'ina228', '4s2p', 'cell', 'power'] },
  { path: '/map', label: 'Mission Map', shortLabel: 'Map', icon: MapIcon, keywords: ['gps', 'geofence', 'waypoints', 'flight'] },
  { path: '/animals', label: 'Animal Records', shortLabel: 'Animals', icon: PawPrint, keywords: ['species', 'rfid', 'profile', 'csv'] },
  { path: '/records', label: 'All Records', shortLabel: 'Records', icon: Database, keywords: ['database', 'detections', 'history', 'bms', 'jobs', 'all'] },
  { path: '/evidence', label: 'Evidence Vault', shortLabel: 'Evidence', icon: ShieldCheck, keywords: ['evidence', 'proof', 'frames', 'incidents', 'snapshots'] },
  { path: '/analytics', label: 'Analytics', shortLabel: 'Analytics', icon: BarChart3, keywords: ['heatmap', 'trends', 'confidence'] },
  { path: '/alerts', label: 'Alerts Center', shortLabel: 'Alerts', icon: Bell, keywords: ['warnings', 'telegram', 'email', 'sms'] },
  { path: '/media', label: 'Media Gallery', shortLabel: 'Media', icon: ImageIcon, keywords: ['snapshots', 'clips', 'video'] },
  { path: '/image-lab', label: 'Image DIP Lab', shortLabel: 'DIP Lab', icon: FlaskConical, keywords: ['matlab', 'enhancement', 'histogram', 'sobel', 'canny', 'gamma', 'filter', 'edge', 'noise'] },
  { path: '/reports', label: 'Reports', shortLabel: 'Reports', icon: FileText, keywords: ['pdf', 'csv', 'daily', 'weekly'] },
  { path: '/training', label: 'Model & Training', shortLabel: 'Training', icon: GraduationCap, keywords: ['yolo11', 'yolov8', 'dataset', 'map'] },
  { path: '/settings', label: 'Settings', shortLabel: 'Settings', icon: Settings, keywords: ['cameras', 'thresholds', 'theme', 'api'] },
  { path: '/status', label: 'System Status', shortLabel: 'Status', icon: Cpu, keywords: ['health', 'modules', 'diagnostics'] },
];

export { Activity };
