import { useMemo, useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { BarChart3 } from 'lucide-react';
import { ComparisonMetrics, HistogramData, ImageStats } from '@/lib/matlabDip';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';

interface DipHistogramPanelProps {
  origHist: HistogramData;
  procHist: HistogramData;
  origStats: ImageStats;
  procStats: ImageStats;
  comparison: ComparisonMetrics;
  computedThreshold?: number;
}

export function DipHistogramPanel({
  origHist,
  procHist,
  origStats,
  procStats,
  comparison,
  computedThreshold,
}: DipHistogramPanelProps) {
  const [channelMode, setChannelMode] = useState<'luminance' | 'rgb' | 'compare'>('compare');

  // Bin 256 values into 64 clean buckets of width 4 for fast crisp Recharts rendering
  const chartData = useMemo(() => {
    const bins: Array<{
      intensity: number;
      origLum: number;
      procLum: number;
      red: number;
      green: number;
      blue: number;
    }> = [];

    for (let i = 0; i < 256; i += 2) {
      bins.push({
        intensity: i,
        origLum: origHist.luminance[i] + origHist.luminance[i + 1],
        procLum: procHist.luminance[i] + procHist.luminance[i + 1],
        red: procHist.red[i] + procHist.red[i + 1],
        green: procHist.green[i] + procHist.green[i + 1],
        blue: procHist.blue[i] + procHist.blue[i + 1],
      });
    }
    return bins;
  }, [origHist, procHist]);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
      {/* Histogram Visualization (imhist) */}
      <Card className="glass-card xl:col-span-2">
        <CardHeader className="pb-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <CardTitle className="text-sm flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-emerald-400" />
              <span>Histogram Analysis — <code className="font-mono-tech text-xs text-emerald-400">imhist(I)</code></span>
            </CardTitle>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              Intensity distribution across 0–255 quantization levels (Original vs Processed)
            </p>
          </div>
          <div className="flex items-center gap-1 bg-secondary/70 p-1 rounded-lg text-[11px]">
            {(
              [
                { id: 'compare', label: 'Before vs After' },
                { id: 'rgb', label: 'RGB Planes' },
                { id: 'luminance', label: 'Processed Y' },
              ] as const
            ).map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setChannelMode(m.id)}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  channelMode === m.id
                    ? 'bg-emerald-600 text-white shadow-sm'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>
        </CardHeader>

        <CardContent>
          <div className="h-56 w-full min-w-0">
            <ResponsiveContainer width="100%" height={224} minWidth={0}>
              <AreaChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                <XAxis
                  dataKey="intensity"
                  tick={{ fontSize: 10, fill: '#94a3b8' }}
                  ticks={[0, 64, 128, 192, 254]}
                />
                <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} width={46} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '0.5rem',
                    fontSize: '11px',
                    color: '#f8fafc',
                  }}
                  labelFormatter={(val) => `Intensity Level: ${val}–${Number(val) + 1}`}
                />
                {typeof computedThreshold === 'number' && (
                  <ReferenceLine
                    x={computedThreshold - (computedThreshold % 2)}
                    stroke="#f59e0b"
                    strokeDasharray="4 4"
                    label={{ value: `T=${computedThreshold}`, fill: '#f59e0b', fontSize: 10, position: 'top' }}
                  />
                )}
                {channelMode === 'compare' && (
                  <>
                    <Area
                      type="monotone"
                      dataKey="origLum"
                      name="Original (Y)"
                      stroke="#64748b"
                      fill="#64748b"
                      fillOpacity={0.18}
                      strokeWidth={1.5}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="procLum"
                      name="Processed (Y)"
                      stroke="#10b981"
                      fill="#10b981"
                      fillOpacity={0.28}
                      strokeWidth={2}
                      isAnimationActive={false}
                    />
                  </>
                )}
                {channelMode === 'luminance' && (
                  <Area
                    type="monotone"
                    dataKey="procLum"
                    name="Processed Luminance"
                    stroke="#10b981"
                    fill="#10b981"
                    fillOpacity={0.35}
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                )}
                {channelMode === 'rgb' && (
                  <>
                    <Area
                      type="monotone"
                      dataKey="red"
                      name="Red (Ch 1)"
                      stroke="#ef4444"
                      fill="#ef4444"
                      fillOpacity={0.18}
                      strokeWidth={1.6}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="green"
                      name="Green (Ch 2)"
                      stroke="#22c55e"
                      fill="#22c55e"
                      fillOpacity={0.18}
                      strokeWidth={1.6}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="blue"
                      name="Blue (Ch 3)"
                      stroke="#3b82f6"
                      fill="#3b82f6"
                      fillOpacity={0.18}
                      strokeWidth={1.6}
                      isAnimationActive={false}
                    />
                  </>
                )}
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>

      {/* MATLAB Workspace Statistical Inspector */}
      <Card className="glass-card">
        <CardHeader className="pb-2">
          <div className="flex items-center justify-between">
            <CardTitle className="text-sm">Intensity & Noise Metrics</CardTitle>
            <Badge variant={procStats.isGrayscale ? 'secondary' : 'default'}>
              {procStats.isGrayscale ? 'Grayscale' : 'RGB 24-bit'}
            </Badge>
          </div>
          <p className="text-[11px] text-muted-foreground">
            MATLAB Workspace statistical comparison (<code className="font-mono-tech">I</code> vs <code className="font-mono-tech">I_out</code>)
          </p>
        </CardHeader>
        <CardContent className="space-y-2.5 text-xs">
          <div className="grid grid-cols-3 text-[10px] font-mono-tech uppercase text-muted-foreground border-b border-border/60 pb-1">
            <span>Metric</span>
            <span className="text-right">Original (I)</span>
            <span className="text-right text-emerald-400">Processed</span>
          </div>

          {[
            { label: 'Range [min, max]', orig: `${origStats.min}–${origStats.max}`, proc: `${procStats.min}–${procStats.max}` },
            { label: 'Mean Intensity μ', orig: origStats.mean.toFixed(1), proc: procStats.mean.toFixed(1) },
            { label: 'Std Dev σ', orig: origStats.std.toFixed(1), proc: procStats.std.toFixed(1) },
            { label: 'Median', orig: `${origStats.median}`, proc: `${procStats.median}` },
            { label: 'Entropy (bits/px)', orig: origStats.entropy.toFixed(2), proc: procStats.entropy.toFixed(2) },
            { label: 'Est. Noise σ̂', orig: origStats.estimatedNoiseSigma.toFixed(2), proc: procStats.estimatedNoiseSigma.toFixed(2) },
            { label: 'Impulse Spikes', orig: `${origStats.impulseNoisePct}%`, proc: `${procStats.impulseNoisePct}%` },
          ].map((row) => (
            <div key={row.label} className="grid grid-cols-3 items-center font-mono-tech text-[11px]">
              <span className="font-sans text-muted-foreground truncate">{row.label}</span>
              <span className="text-right">{row.orig}</span>
              <span className="text-right font-semibold text-emerald-400">{row.proc}</span>
            </div>
          ))}

          <div className="pt-2 mt-2 border-t border-border/60 grid grid-cols-3 gap-2 text-center">
            <div className="rounded-lg bg-secondary/50 p-1.5">
              <div className="text-[10px] text-muted-foreground">Otsu T</div>
              <div className="font-mono-tech font-bold text-amber-400">{origStats.otsuThreshold}</div>
            </div>
            <div className="rounded-lg bg-secondary/50 p-1.5">
              <div className="text-[10px] text-muted-foreground">MSE</div>
              <div className="font-mono-tech font-bold">{comparison.mse}</div>
            </div>
            <div className="rounded-lg bg-secondary/50 p-1.5">
              <div className="text-[10px] text-muted-foreground">PSNR</div>
              <div className="font-mono-tech font-bold text-sky-400">
                {comparison.psnr === null ? '∞ dB' : `${comparison.psnr} dB`}
              </div>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
