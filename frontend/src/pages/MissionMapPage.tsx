import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Circle,
  CircleMarker,
  MapContainer,
  Marker,
  Polygon,
  Polyline,
  Popup,
  TileLayer,
  useMap,
  useMapEvents,
} from 'react-leaflet';
import L from 'leaflet';
import {
  Crosshair,
  Home,
  Layers,
  Map as MapIcon,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  Undo2,
} from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { DetectionRecord } from '@/types/api';
import { useBMSTelemetry } from '@/hooks/useBMSTelemetry';
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { SimulatedBadge } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';

// User's Ground Control Station / Home Base (SSGMCE, Shegaon)
const HOME_LAT = 20.7804738;
const HOME_LON = 76.6780264;

const DEFAULT_GEOFENCE: [number, number][] = [
  [20.7824, 76.676],
  [20.7824, 76.68],
  [20.7785, 76.68],
  [20.7785, 76.676],
];

type MapLayerKey = 'satellite' | 'dark' | 'street';

const TILE_LAYERS: Record<MapLayerKey, { label: string; url: string; attribution: string }> = {
  satellite: {
    label: 'Satellite',
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics',
  },
  dark: {
    label: 'Dark Tactical',
    url: 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
    attribution: '&copy; OpenStreetMap &copy; CARTO',
  },
  street: {
    label: 'Street',
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors',
  },
};

const droneIcon = L.divIcon({
  className: 'mission-drone-icon',
  html: '<div style="width:20px;height:20px;border-radius:9999px;background:#10b981;border:3px solid #ecfdf5;box-shadow:0 0 16px #10b981;"></div>',
  iconSize: [20, 20],
  iconAnchor: [10, 10],
});

const homeIcon = L.divIcon({
  className: 'mission-home-icon',
  html: '<div style="width:18px;height:18px;border-radius:4px;background:#0ea5e9;border:2px solid #f0f9ff;box-shadow:0 0 12px #0ea5e9;"></div>',
  iconSize: [18, 18],
  iconAnchor: [9, 9],
});

function MapViewportController({
  center,
  followDrone,
  triggerCount,
}: {
  center: [number, number];
  followDrone: boolean;
  triggerCount: number;
}) {
  const map = useMap();

  useEffect(() => {
    if (followDrone || triggerCount > 0) {
      map.setView(center, map.getZoom(), { animate: true });
    }
  }, [center, followDrone, triggerCount, map]);

  return null;
}

function GeofenceClickHandler({
  drawMode,
  onAddPoint,
}: {
  drawMode: boolean;
  onAddPoint: (latlng: [number, number]) => void;
}) {
  useMapEvents({
    click(e) {
      if (drawMode) {
        onAddPoint([Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6))]);
      }
    },
  });
  return null;
}

export function MissionMapPage() {
  const { apiUrl, pushToast } = useAppStore();
  const { snapshot } = useBMSTelemetry();

  const [layer, setLayer] = useState<MapLayerKey>('satellite');
  const [followDrone, setFollowDrone] = useState(false);
  const [recenterTick, setRecenterTick] = useState(0);
  const [targetCenter, setTargetCenter] = useState<[number, number]>([HOME_LAT, HOME_LON]);

  const [flightPath, setFlightPath] = useState<[number, number][]>([]);
  const [drawGeofence, setDrawGeofence] = useState(false);
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [geofence, setGeofence] = useState<[number, number][]>(DEFAULT_GEOFENCE);

  const settingsQuery = useQuery<{ geofence_polygon?: [number, number][] }>({
    queryKey: ['settings-map', apiUrl],
    queryFn: () => apiFetch('/settings'),
    retry: 1,
  });

  const historyQuery = useQuery<{ count: number; detections: DetectionRecord[] }>({
    queryKey: ['map-history', apiUrl],
    queryFn: () => apiFetch('/history?limit=200'),
    refetchInterval: 10000,
    retry: 1,
  });

  useEffect(() => {
    const poly = settingsQuery.data?.geofence_polygon;
    if (poly && poly.length >= 3) {
      setGeofence(poly);
    }
  }, [settingsQuery.data]);

  const droneLat = snapshot?.drone?.latitude ?? HOME_LAT;
  const droneLon = snapshot?.drone?.longitude ?? HOME_LON;

  useEffect(() => {
    setFlightPath((prev) => {
      const last = prev[prev.length - 1];
      if (!last || Math.abs(last[0] - droneLat) > 1e-6 || Math.abs(last[1] - droneLon) > 1e-6) {
        return [...prev.slice(-119), [droneLat, droneLon]];
      }
      return prev;
    });
    if (followDrone) {
      setTargetCenter([droneLat, droneLon]);
    }
  }, [droneLat, droneLon, followDrone]);

  const { coverageHectares, perimeterMeters } = useMemo(() => {
    if (geofence.length < 3) return { coverageHectares: 0, perimeterMeters: 0 };
    const latMid = geofence.reduce((s, p) => s + p[0], 0) / geofence.length;
    const mPerDegLat = 111320;
    const mPerDegLon = 111320 * Math.cos((latMid * Math.PI) / 180);
    let area = 0;
    let perim = 0;
    for (let i = 0; i < geofence.length; i++) {
      const [lat1, lon1] = geofence[i];
      const [lat2, lon2] = geofence[(i + 1) % geofence.length];
      area += lon1 * mPerDegLon * (lat2 * mPerDegLat) - lon2 * mPerDegLon * (lat1 * mPerDegLat);
      perim += Math.hypot((lat2 - lat1) * mPerDegLat, (lon2 - lon1) * mPerDegLon);
    }
    return {
      coverageHectares: Math.abs(area / 2) / 10000,
      perimeterMeters: perim,
    };
  }, [geofence]);

  async function saveGeofence() {
    try {
      await apiFetch('/settings', {
        method: 'PUT',
        body: JSON.stringify({ geofence_polygon: geofence }),
      });
      setDrawGeofence(false);
      pushToast({ title: 'Geofence polygon saved', variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Failed to save geofence', description: (e as Error).message, variant: 'destructive' });
    }
  }

  const gpsDetections = (historyQuery.data?.detections ?? []).filter(
    (d) => d.gps_lat != null && d.gps_lon != null
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <MapIcon className="h-5 w-5 text-emerald-400" /> Mission Map
          </h1>
          <p className="text-xs text-muted-foreground font-mono-tech mt-0.5">
            Base Station: {HOME_LAT.toFixed(6)}° N, {HOME_LON.toFixed(6)}° E (SSGMCE Shegaon)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <SimulatedBadge isSimulated={Boolean(snapshot?.is_simulated)} label="SIMULATED GPS" />
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setFollowDrone(false);
              setTargetCenter([HOME_LAT, HOME_LON]);
              setRecenterTick((t) => t + 1);
            }}
          >
            <Home className="h-3.5 w-3.5" /> Home Base
          </Button>
          <Button
            size="sm"
            variant={followDrone ? 'default' : 'outline'}
            onClick={() => {
              setFollowDrone((f) => !f);
              setTargetCenter([droneLat, droneLon]);
              setRecenterTick((t) => t + 1);
            }}
          >
            <Crosshair className="h-3.5 w-3.5" /> {followDrone ? 'Following Drone' : 'Center on Drone'}
          </Button>
        </div>
      </div>

      {/* Telemetry & Geofence Metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <Card className="glass-card">
          <CardHeader className="pb-1"><CardDescription>Drone Coordinates</CardDescription></CardHeader>
          <CardContent className="font-mono-tech text-xs font-bold text-emerald-400">
            {droneLat.toFixed(5)}, {droneLon.toFixed(5)}
          </CardContent>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-1"><CardDescription>Flight Mode / Alt</CardDescription></CardHeader>
          <CardContent className="font-display text-base font-bold">
            {snapshot?.drone?.flight_mode ?? 'STANDBY'} · {snapshot?.drone?.relative_alt_m ?? 70}m
          </CardContent>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-1"><CardDescription>Geofence Area</CardDescription></CardHeader>
          <CardContent className="font-display text-base font-bold">
            {coverageHectares.toFixed(2)} ha
          </CardContent>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-1"><CardDescription>Perimeter Length</CardDescription></CardHeader>
          <CardContent className="font-display text-base font-bold">
            {(perimeterMeters / 1000).toFixed(2)} km
          </CardContent>
        </Card>
        <Card className="glass-card">
          <CardHeader className="pb-1"><CardDescription>GPS Sightings</CardDescription></CardHeader>
          <CardContent className="font-display text-base font-bold text-emerald-400">
            {gpsDetections.length}
          </CardContent>
        </Card>
      </div>

      {/* Map Toolbar */}
      <Card className="glass-card">
        <CardContent className="p-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-xs text-muted-foreground mr-1">
              <Layers className="h-3.5 w-3.5" /> Layer:
            </span>
            {(Object.keys(TILE_LAYERS) as MapLayerKey[]).map((key) => (
              <Button
                key={key}
                size="sm"
                variant={layer === key ? 'default' : 'outline'}
                onClick={() => setLayer(key)}
              >
                {TILE_LAYERS[key].label}
              </Button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer mr-2">
              <input
                type="checkbox"
                checked={showHeatmap}
                onChange={(e) => setShowHeatmap(e.target.checked)}
                className="accent-emerald-500"
              />
              Heatmap Rings
            </label>
            <Button
              size="sm"
              variant={drawGeofence ? 'warning' : 'outline'}
              onClick={() => setDrawGeofence((d) => !d)}
            >
              <Plus className="h-3.5 w-3.5" />
              {drawGeofence ? 'Click Map to Add Points' : 'Draw Geofence'}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setGeofence((g) => g.slice(0, -1))}
              disabled={geofence.length === 0}
            >
              <Undo2 className="h-3.5 w-3.5" /> Undo
            </Button>
            <Button size="sm" variant="outline" onClick={() => setGeofence(DEFAULT_GEOFENCE)}>
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </Button>
            <Button size="sm" variant="outline" onClick={() => setGeofence([])}>
              <Trash2 className="h-3.5 w-3.5" /> Clear
            </Button>
            <Button size="sm" onClick={saveGeofence} disabled={geofence.length < 3}>
              <Save className="h-3.5 w-3.5" /> Save
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Interactive Leaflet Map */}
      <Card className="glass-card">
        <CardContent className="p-3">
          <div className="h-[540px] w-full rounded-xl overflow-hidden border border-border relative z-0">
            <MapContainer center={[HOME_LAT, HOME_LON]} zoom={16} className="h-full w-full">
              <TileLayer
                key={layer}
                attribution={TILE_LAYERS[layer].attribution}
                url={TILE_LAYERS[layer].url}
              />
              <MapViewportController
                center={targetCenter}
                followDrone={followDrone}
                triggerCount={recenterTick}
              />
              <GeofenceClickHandler
                drawMode={drawGeofence}
                onAddPoint={(pt) => setGeofence((g) => [...g, pt])}
              />

              {/* Home Base GCS + 250m RTH Safety Zone */}
              <Circle
                center={[HOME_LAT, HOME_LON]}
                radius={250}
                pathOptions={{ color: '#0ea5e9', fillColor: '#0ea5e9', fillOpacity: 0.06, dashArray: '6 6' }}
              />
              <Marker position={[HOME_LAT, HOME_LON]} icon={homeIcon}>
                <Popup>
                  <strong>Ground Control Station</strong><br />
                  SSGMCE Shegaon<br />
                  {HOME_LAT.toFixed(6)}, {HOME_LON.toFixed(6)}
                </Popup>
              </Marker>

              {/* Geofence Polygon */}
              {geofence.length >= 3 && (
                <Polygon
                  positions={geofence}
                  pathOptions={{ color: '#f59e0b', fillColor: '#f59e0b', fillOpacity: 0.14, weight: 2 }}
                />
              )}

              {/* Waypoint Markers */}
              {geofence.map((wp, idx) => (
                <CircleMarker
                  key={`wp-${idx}`}
                  center={wp}
                  radius={5}
                  pathOptions={{ color: '#38bdf8', fillColor: '#38bdf8', fillOpacity: 0.95 }}
                >
                  <Popup>
                    Waypoint #{idx + 1}<br />
                    {wp[0].toFixed(5)}, {wp[1].toFixed(5)}
                  </Popup>
                </CircleMarker>
              ))}

              {/* Drone Flight Trail */}
              {flightPath.length > 1 && (
                <Polyline positions={flightPath} pathOptions={{ color: '#10b981', weight: 3 }} />
              )}

              {/* Live Drone Marker */}
              <Marker position={[droneLat, droneLon]} icon={droneIcon}>
                <Popup>
                  <strong>Drone Alpha-1</strong>{' '}
                  <Badge variant={snapshot?.is_simulated ? 'simulated' : 'default'}>
                    {snapshot?.is_simulated ? 'SIMULATED' : 'HARDWARE'}
                  </Badge>
                  <br />
                  Alt: {snapshot?.drone?.relative_alt_m ?? 70} m · Speed: {snapshot?.drone?.ground_speed_mps ?? 0} m/s
                  <br />
                  Battery: {snapshot?.pack?.soc_pct?.toFixed(1) ?? 'N/A'}%
                </Popup>
              </Marker>

              {/* GPS-Tagged Sightings */}
              {gpsDetections.map((d) => (
                <CircleMarker
                  key={d.id}
                  center={[d.gps_lat as number, d.gps_lon as number]}
                  radius={showHeatmap ? 16 : 6}
                  pathOptions={{
                    color: '#10b981',
                    fillColor: '#10b981',
                    fillOpacity: showHeatmap ? 0.3 : 0.85,
                    weight: showHeatmap ? 0 : 2,
                  }}
                >
                  <Popup>
                    {d.species} ({(d.confidence * 100).toFixed(1)}%)
                  </Popup>
                </CircleMarker>
              ))}
            </MapContainer>
          </div>
          {gpsDetections.length === 0 && (
            <div className="text-[11px] font-mono-tech text-muted-foreground mt-2">
              Note: No GPS-tagged wildlife sightings logged in the database yet; map displays Ground Control Station, drone telemetry, and geofence perimeter.
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
