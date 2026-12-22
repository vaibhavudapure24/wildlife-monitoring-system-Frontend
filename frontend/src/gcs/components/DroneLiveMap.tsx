import { useMemo, useState } from 'react';
import {
  CircleMarker,
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMapEvents,
} from 'react-leaflet';
import L from 'leaflet';
import { Crosshair, Layers } from 'lucide-react';
import type { GCSTelemetry, GCSWaypoint, GCSWildlifeResponse } from '../types';

type MapLayerKey = 'satellite' | 'terrain' | 'dark' | 'street';

const LAYERS: Record<MapLayerKey, { label: string; url: string; attribution: string }> = {
  satellite: {
    label: 'Satellite',
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Tiles &copy; Esri',
  },
  terrain: {
    label: 'Terrain',
    url: 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenTopoMap (CC-BY-SA)',
  },
  dark: {
    label: 'Dark Tactical',
    url: 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
    attribution: '&copy; CARTO',
  },
  street: {
    label: 'Street',
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap',
  },
};

function createDroneHeadingIcon(headingDeg: number) {
  return L.divIcon({
    className: 'gcs-drone-icon',
    html: `<div style="transform:rotate(${headingDeg}deg);width:26px;height:26px;display:flex;align-items:center;justify-content:center;">
      <svg width="24" height="24" viewBox="0 0 24 24" fill="#10b981" stroke="#ecfdf5" stroke-width="1.8">
        <polygon points="12,2 20,21 12,16 4,21" />
      </svg>
    </div>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });
}

const homeIcon = L.divIcon({
  className: 'gcs-home-icon',
  html: '<div style="width:20px;height:20px;border-radius:6px;background:#0ea5e9;border:2px solid #fff;color:#fff;font-size:11px;font-weight:700;display:flex;align-items:center;justify-content:center;">H</div>',
  iconSize: [20, 20],
  iconAnchor: [10, 10],
});

function MapClickHandler({
  onSelect,
}: {
  onSelect?: (lat: number, lon: number) => void;
}) {
  useMapEvents({
    click(e) {
      onSelect?.(Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6)));
    },
  });
  return null;
}

export function DroneLiveMap({
  telemetry,
  wildlife = [],
  waypoints = [],
  heightClass = 'h-[420px]',
  onMapSelect,
  selectHint,
}: {
  telemetry: GCSTelemetry;
  wildlife?: GCSWildlifeResponse['detections'];
  waypoints?: GCSWaypoint[];
  heightClass?: string;
  onMapSelect?: (lat: number, lon: number) => void;
  selectHint?: string;
}) {
  const [layer, setLayer] = useState<MapLayerKey>('satellite');
  const [pickedCoord, setPickedCoord] = useState<{ lat: number; lon: number } | null>(null);

  const droneLat = telemetry.gps.lat ?? telemetry.home.lat;
  const droneLon = telemetry.gps.lon ?? telemetry.home.lon;
  const droneIcon = useMemo(() => createDroneHeadingIcon(telemetry.heading_deg || 0), [telemetry.heading_deg]);

  const flightPath = useMemo<[number, number][]>(
    () => telemetry.path.map((p) => [p.lat, p.lon]),
    [telemetry.path]
  );

  const wpPath = useMemo<[number, number][]>(
    () => waypoints.map((w) => [w.lat, w.lon]),
    [waypoints]
  );

  const layerCfg = LAYERS[layer];

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs">
          <Layers className="h-3.5 w-3.5 text-emerald-400" />
          {(Object.keys(LAYERS) as MapLayerKey[]).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => setLayer(k)}
              className={`px-2.5 py-1 rounded-md border text-xs transition ${
                layer === k
                  ? 'border-emerald-500/60 bg-emerald-500/20 text-emerald-300'
                  : 'border-border bg-secondary/50 text-muted-foreground hover:text-foreground'
              }`}
            >
              {LAYERS[k].label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2 text-[11px] font-mono-tech text-muted-foreground">
          {selectHint && <span className="text-emerald-400">{selectHint}</span>}
          {pickedCoord && (
            <span className="inline-flex items-center gap-1 rounded bg-secondary px-2 py-0.5 text-foreground">
              <Crosshair className="h-3 w-3 text-sky-400" />
              Selected: {pickedCoord.lat.toFixed(6)}, {pickedCoord.lon.toFixed(6)}
            </span>
          )}
        </div>
      </div>

      <div className={`w-full ${heightClass} rounded-xl overflow-hidden border border-slate-700/80`}>
        <MapContainer center={[droneLat, droneLon]} zoom={16} className="h-full w-full">
          <TileLayer url={layerCfg.url} attribution={layerCfg.attribution} />
          <MapClickHandler
            onSelect={(lat, lon) => {
              setPickedCoord({ lat, lon });
              onMapSelect?.(lat, lon);
            }}
          />

          {/* Home Base */}
          <Marker position={[telemetry.home.lat, telemetry.home.lon]} icon={homeIcon}>
            <Popup>
              <div className="text-xs">
                <strong>Home Launch</strong>
                <div>
                  {telemetry.home.lat.toFixed(6)}, {telemetry.home.lon.toFixed(6)}
                </div>
              </div>
            </Popup>
          </Marker>

          {/* Flight Path Polyline */}
          {flightPath.length > 1 && (
            <Polyline positions={flightPath} pathOptions={{ color: '#10b981', weight: 3, opacity: 0.85 }} />
          )}

          {/* Mission Waypoints Polyline & Markers */}
          {wpPath.length > 1 && (
            <Polyline positions={wpPath} pathOptions={{ color: '#f59e0b', weight: 2.5, dashArray: '6 4' }} />
          )}
          {waypoints.map((wp, i) => (
            <CircleMarker
              key={`${wp.seq}-${i}`}
              center={[wp.lat, wp.lon]}
              radius={7}
              pathOptions={{ color: '#f59e0b', fillColor: '#f59e0b', fillOpacity: 0.85 }}
            >
              <Popup>
                <div className="text-xs">
                  <strong>
                    WP #{i + 1} ({wp.action})
                  </strong>
                  <div>Alt: {wp.alt_m}m | Speed: {wp.speed_mps} m/s</div>
                  <div>
                    {wp.lat.toFixed(6)}, {wp.lon.toFixed(6)}
                  </div>
                </div>
              </Popup>
            </CircleMarker>
          ))}

          {/* Wildlife Detection Pins */}
          {wildlife
            .filter((d) => d.gps_lat !== null && d.gps_lon !== null)
            .slice(0, 40)
            .map((d) => (
              <CircleMarker
                key={`det-${d.id}`}
                center={[d.gps_lat!, d.gps_lon!]}
                radius={6}
                pathOptions={{ color: '#ef4444', fillColor: '#ef4444', fillOpacity: 0.85 }}
              >
                <Popup>
                  <div className="text-xs">
                    <strong className="capitalize">{d.species}</strong> ({(d.confidence * 100).toFixed(0)}%)
                    {d.simulated && <span className="ml-1 text-amber-600">[SIM]</span>}
                    <div>
                      {d.gps_lat?.toFixed(6)}, {d.gps_lon?.toFixed(6)}
                    </div>
                  </div>
                </Popup>
              </CircleMarker>
            ))}

          {/* Live UAV Position Marker */}
          {telemetry.gps.lat !== null && telemetry.gps.lon !== null && (
            <Marker position={[telemetry.gps.lat, telemetry.gps.lon]} icon={droneIcon}>
              <Popup>
                <div className="text-xs space-y-0.5">
                  <strong>UAV ({telemetry.mode})</strong>
                  <div>Mode: {telemetry.flight_mode} | {telemetry.armed ? 'ARMED' : 'DISARMED'}</div>
                  <div>Alt: {(telemetry.relative_alt_m ?? 0).toFixed(1)}m | Spd: {telemetry.ground_speed_mps.toFixed(1)} m/s</div>
                  <div>HDG: {telemetry.heading_deg.toFixed(0)}°</div>
                  <div>
                    {telemetry.gps.lat.toFixed(6)}, {telemetry.gps.lon.toFixed(6)}
                  </div>
                </div>
              </Popup>
            </Marker>
          )}
        </MapContainer>
      </div>
    </div>
  );
}
