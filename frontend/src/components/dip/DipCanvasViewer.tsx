import { useEffect, useRef, useState } from 'react';
import { Columns2, Layers, SplitSquareHorizontal, Crosshair } from 'lucide-react';
import { computeDifferenceImage } from '@/lib/matlabDip';
import { Badge } from '@/components/ui/badge';

export type ComparisonViewMode = 'side_by_side' | 'split_wipe' | 'difference';

interface DipCanvasViewerProps {
  originalImage: ImageData;
  processedImage: ImageData;
  techniqueName: string;
  viewMode: ComparisonViewMode;
  onChangeViewMode: (mode: ComparisonViewMode) => void;
}

interface PixelProbe {
  x: number;
  y: number;
  origRgb: [number, number, number];
  procRgb: [number, number, number];
}

export function DipCanvasViewer({
  originalImage,
  processedImage,
  techniqueName,
  viewMode,
  onChangeViewMode,
}: DipCanvasViewerProps) {
  const origCanvasRef = useRef<HTMLCanvasElement>(null);
  const procCanvasRef = useRef<HTMLCanvasElement>(null);
  const wipeOrigCanvasRef = useRef<HTMLCanvasElement>(null);
  const wipeProcCanvasRef = useRef<HTMLCanvasElement>(null);
  const diffCanvasRef = useRef<HTMLCanvasElement>(null);

  const [wipePercent, setWipePercent] = useState(50);
  const [isDraggingWipe, setIsDraggingWipe] = useState(false);
  const wipeContainerRef = useRef<HTMLDivElement>(null);
  const [probe, setProbe] = useState<PixelProbe | null>(null);

  // Paint ImageData onto active canvas elements whenever inputs or viewMode change
  useEffect(() => {
    const paint = (canvas: HTMLCanvasElement | null, img: ImageData) => {
      if (!canvas) return;
      canvas.width = img.width;
      canvas.height = img.height;
      const ctx = canvas.getContext('2d');
      if (ctx) ctx.putImageData(img, 0, 0);
    };

    if (viewMode === 'side_by_side') {
      paint(origCanvasRef.current, originalImage);
      paint(procCanvasRef.current, processedImage);
    } else if (viewMode === 'split_wipe') {
      paint(wipeOrigCanvasRef.current, originalImage);
      paint(wipeProcCanvasRef.current, processedImage);
    } else {
      paint(procCanvasRef.current, processedImage);
      const diffImg = computeDifferenceImage(originalImage, processedImage);
      paint(diffCanvasRef.current, diffImg);
    }
  }, [originalImage, processedImage, viewMode]);

  const handleMouseProbe = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = e.currentTarget;
    const rect = canvas.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;

    const x = Math.min(
      originalImage.width - 1,
      Math.max(0, Math.floor(((e.clientX - rect.left) / rect.width) * originalImage.width))
    );
    const y = Math.min(
      originalImage.height - 1,
      Math.max(0, Math.floor(((e.clientY - rect.top) / rect.height) * originalImage.height))
    );
    const idx = (y * originalImage.width + x) * 4;
    setProbe({
      x,
      y,
      origRgb: [originalImage.data[idx], originalImage.data[idx + 1], originalImage.data[idx + 2]],
      procRgb: [processedImage.data[idx], processedImage.data[idx + 1], processedImage.data[idx + 2]],
    });
  };

  const updateWipeFromPointer = (clientX: number) => {
    const el = wipeContainerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0) return;
    const pct = Math.min(100, Math.max(0, ((clientX - rect.left) / rect.width) * 100));
    setWipePercent(Math.round(pct));
  };

  return (
    <div className="space-y-3">
      {/* Toolbar: View mode switcher & MATLAB impixelinfo readout */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/70 bg-card/70 px-3 py-2">
        <div className="flex items-center gap-1.5 text-xs">
          <button
            type="button"
            onClick={() => onChangeViewMode('side_by_side')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg font-medium transition ${
              viewMode === 'side_by_side'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-muted-foreground hover:bg-secondary hover:text-foreground'
            }`}
          >
            <Columns2 className="h-3.5 w-3.5" />
            <span>Side-by-Side</span>
          </button>

          <button
            type="button"
            onClick={() => onChangeViewMode('split_wipe')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg font-medium transition ${
              viewMode === 'split_wipe'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-muted-foreground hover:bg-secondary hover:text-foreground'
            }`}
          >
            <SplitSquareHorizontal className="h-3.5 w-3.5" />
            <span>Before / After Wipe</span>
          </button>

          <button
            type="button"
            onClick={() => onChangeViewMode('difference')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg font-medium transition ${
              viewMode === 'difference'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-muted-foreground hover:bg-secondary hover:text-foreground'
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            <span>Difference Map</span>
          </button>
        </div>

        {/* MATLAB impixelinfo Pixel Probe */}
        <div className="flex items-center gap-2 text-[11px] font-mono-tech text-muted-foreground">
          <Crosshair className="h-3.5 w-3.5 text-emerald-400" />
          {probe ? (
            <span>
              (X:{probe.x}, Y:{probe.y}) | I:[{probe.origRgb.join(',')}] → I_out:[
              <span className="text-emerald-400 font-semibold">{probe.procRgb.join(',')}</span>]
            </span>
          ) : (
            <span>Hover canvas for MATLAB impixelinfo readout</span>
          )}
        </div>
      </div>

      {/* Viewports */}
      {viewMode === 'side_by_side' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Original Figure Window */}
          <div className="rounded-xl border border-border/80 bg-[#070b14] overflow-hidden shadow-lg">
            <div className="flex items-center justify-between px-3 py-2 border-b border-border/60 bg-card/80 text-xs">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-slate-400" />
                <span className="font-semibold">Figure 1: Original Image (I)</span>
              </div>
              <Badge variant="secondary">
                {originalImage.width} × {originalImage.height} px
              </Badge>
            </div>
            <div className="p-3 flex items-center justify-center min-h-[260px] max-h-[460px] bg-black/60">
              <canvas
                ref={origCanvasRef}
                onMouseMove={handleMouseProbe}
                onMouseLeave={() => setProbe(null)}
                className="max-w-full max-h-[420px] object-contain rounded border border-white/10 cursor-crosshair"
              />
            </div>
          </div>

          {/* Processed Figure Window */}
          <div className="rounded-xl border border-emerald-500/30 bg-[#070b14] overflow-hidden shadow-lg">
            <div className="flex items-center justify-between px-3 py-2 border-b border-border/60 bg-card/80 text-xs">
              <div className="flex items-center gap-2 min-w-0">
                <span className="h-2 w-2 rounded-full bg-emerald-400 shrink-0" />
                <span className="font-semibold truncate">Figure 2: Processed — {techniqueName}</span>
              </div>
              <Badge variant="default" className="shrink-0">
                {processedImage.width} × {processedImage.height} px
              </Badge>
            </div>
            <div className="p-3 flex items-center justify-center min-h-[260px] max-h-[460px] bg-black/60">
              <canvas
                ref={procCanvasRef}
                onMouseMove={handleMouseProbe}
                onMouseLeave={() => setProbe(null)}
                className="max-w-full max-h-[420px] object-contain rounded border border-emerald-500/20 cursor-crosshair"
              />
            </div>
          </div>
        </div>
      )}

      {viewMode === 'split_wipe' && (
        <div className="rounded-xl border border-emerald-500/30 bg-[#070b14] overflow-hidden shadow-lg">
          <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b border-border/60 bg-card/80 text-xs">
            <span className="font-semibold">
              Interactive Wipe Comparison: Original (Left) vs {techniqueName} (Right)
            </span>
            <div className="flex items-center gap-2">
              <span className="text-[11px] font-mono-tech text-muted-foreground">Split: {wipePercent}%</span>
              <input
                type="range"
                min={0}
                max={100}
                value={wipePercent}
                onChange={(e) => setWipePercent(Number(e.target.value))}
                className="w-28 accent-emerald-500"
                aria-label="Before and after split position"
              />
            </div>
          </div>

          <div className="p-4 flex justify-center bg-black/70">
            <div
              ref={wipeContainerRef}
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId);
                setIsDraggingWipe(true);
                updateWipeFromPointer(e.clientX);
              }}
              onPointerMove={(e) => {
                if (isDraggingWipe) updateWipeFromPointer(e.clientX);
              }}
              onPointerUp={(e) => {
                if (e.currentTarget.hasPointerCapture(e.pointerId)) {
                  e.currentTarget.releasePointerCapture(e.pointerId);
                }
                setIsDraggingWipe(false);
              }}
              onPointerCancel={() => setIsDraggingWipe(false)}
              className="relative inline-block select-none cursor-ew-resize overflow-hidden rounded border border-white/10"
            >
              {/* Base layer: Processed image */}
              <canvas
                ref={wipeProcCanvasRef}
                onMouseMove={handleMouseProbe}
                className="block max-w-full max-h-[460px] w-auto h-auto"
              />

              {/* Clipped overlay layer: Original image */}
              <div
                className="absolute inset-0 overflow-hidden pointer-events-none"
                style={{ clipPath: `inset(0 ${100 - wipePercent}% 0 0)` }}
              >
                <canvas
                  ref={wipeOrigCanvasRef}
                  className="block w-full h-full"
                />
              </div>

              {/* Labels */}
              <div className="absolute top-2.5 left-2.5 px-2 py-0.5 rounded bg-black/75 text-[10px] font-mono-tech text-slate-200 border border-white/15 pointer-events-none">
                BEFORE (I)
              </div>
              <div className="absolute top-2.5 right-2.5 px-2 py-0.5 rounded bg-emerald-950/85 text-[10px] font-mono-tech text-emerald-300 border border-emerald-500/40 pointer-events-none">
                AFTER (I_out)
              </div>

              {/* Curtain divider line */}
              <div
                className="absolute top-0 bottom-0 w-0.5 bg-emerald-400 shadow-[0_0_10px_#10b981] pointer-events-none"
                style={{ left: `${wipePercent}%` }}
              >
                <div className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 h-7 w-7 rounded-full bg-emerald-500 text-slate-950 flex items-center justify-center shadow-lg border-2 border-white">
                  <SplitSquareHorizontal className="h-3.5 w-3.5" />
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {viewMode === 'difference' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-xl border border-emerald-500/30 bg-[#070b14] overflow-hidden shadow-lg">
            <div className="flex items-center justify-between px-3 py-2 border-b border-border/60 bg-card/80 text-xs">
              <span className="font-semibold truncate">Processed — {techniqueName}</span>
              <Badge variant="default">I_out</Badge>
            </div>
            <div className="p-3 flex items-center justify-center min-h-[260px] max-h-[460px] bg-black/60">
              <canvas
                ref={procCanvasRef}
                onMouseMove={handleMouseProbe}
                className="max-w-full max-h-[420px] object-contain rounded border border-emerald-500/20 cursor-crosshair"
              />
            </div>
          </div>

          <div className="rounded-xl border border-amber-500/30 bg-[#070b14] overflow-hidden shadow-lg">
            <div className="flex items-center justify-between px-3 py-2 border-b border-border/60 bg-card/80 text-xs">
              <span className="font-semibold">Absolute Difference Residual (2 × |I − I_out|)</span>
              <Badge variant="warning">imabsdiff</Badge>
            </div>
            <div className="p-3 flex items-center justify-center min-h-[260px] max-h-[460px] bg-black/60">
              <canvas
                ref={diffCanvasRef}
                onMouseMove={handleMouseProbe}
                className="max-w-full max-h-[420px] object-contain rounded border border-amber-500/20 cursor-crosshair"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
