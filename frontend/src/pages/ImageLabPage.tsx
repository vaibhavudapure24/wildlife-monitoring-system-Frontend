import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Activity,
  AlertCircle,
  Check,
  Copy,
  Download,
  Eye,
  FileImage,
  FlaskConical,
  RotateCcw,
  Sliders,
  Sparkles,
  Terminal,
  Upload,
} from 'lucide-react';
import {
  DEFAULT_DIP_PARAMS,
  DIP_TECHNIQUES,
  DipModuleCategory,
  DipParams,
  DipTechniqueId,
  SamplePresetId,
  generateSampleImageData,
  processMatlabDip,
} from '@/lib/matlabDip';
import { DipCanvasViewer, ComparisonViewMode } from '@/components/dip/DipCanvasViewer';
import { DipHistogramPanel } from '@/components/dip/DipHistogramPanel';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useAppStore } from '@/store/useAppStore';

const SUPPORTED_IMAGE_EXTS = new Set(['png', 'jpg', 'jpeg', 'webp', 'bmp', 'gif']);
const MAX_DIM = 960; // Keeps real-time spatial & median convolutions responsive without blocking UI

function loadImageElementToImageData(img: HTMLImageElement): ImageData {
  let w = img.naturalWidth || img.width;
  let h = img.naturalHeight || img.height;
  if (w > MAX_DIM || h > MAX_DIM) {
    const scale = Math.min(MAX_DIM / w, MAX_DIM / h);
    w = Math.max(1, Math.round(w * scale));
    h = Math.max(1, Math.round(h * scale));
  }
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('HTML5 2D Canvas context is unavailable.');
  ctx.drawImage(img, 0, 0, w, h);
  return ctx.getImageData(0, 0, w, h);
}

export function ImageLabPage() {
  const pushToast = useAppStore((s) => s.pushToast);
  const [searchParams] = useSearchParams();
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Immutable original image buffer (never modified directly)
  const [originalImage, setOriginalImage] = useState<ImageData>(() =>
    generateSampleImageData('wildlife_twilight')
  );
  const [imageMeta, setImageMeta] = useState<{ name: string; source: string }>({
    name: 'wildlife_twilight_sample.png',
    source: 'Built-in Wildlife Twilight Preset',
  });

  // Processing state
  const [activeModule, setActiveModule] = useState<DipModuleCategory>('enhancement');
  const [technique, setTechnique] = useState<DipTechniqueId>('gamma');
  const [params, setParams] = useState<DipParams>(DEFAULT_DIP_PARAMS);
  const [viewMode, setViewMode] = useState<ComparisonViewMode>('side_by_side');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copiedCmd, setCopiedCmd] = useState(false);

  // Support deep-link from Media Gallery (?imageUrl=...&name=...)
  useEffect(() => {
    const urlParam = searchParams.get('imageUrl');
    const nameParam = searchParams.get('name');
    if (!urlParam) return;

    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      try {
        const imgData = loadImageElementToImageData(img);
        setOriginalImage(imgData);
        setImageMeta({
          name: nameParam || 'wildlife_snapshot.jpg',
          source: 'Wildlife Media Gallery Snapshot',
        });
        setErrorMsg(null);
        pushToast({
          title: 'Snapshot Loaded into MATLAB DIP Lab',
          description: `${nameParam || 'Snapshot'} (${imgData.width}×${imgData.height}) ready for analysis.`,
          variant: 'success',
        });
      } catch (err) {
        setErrorMsg((err as Error).message || 'Could not decode remote image pixels.');
      }
    };
    img.onerror = () => {
      setErrorMsg('Unable to load image from URL. Please upload a local PNG/JPG/WEBP/BMP file.');
    };
    img.src = urlParam;
  }, [searchParams, pushToast]);

  const activeTechDef = useMemo(
    () => DIP_TECHNIQUES.find((t) => t.id === technique) ?? DIP_TECHNIQUES[0],
    [technique]
  );

  // Execute MATLAB DIP operation independently on immutable originalImage
  const dipResult = useMemo(() => {
    return processMatlabDip(originalImage, technique, params);
  }, [originalImage, technique, params]);

  const enhancementTechs = useMemo(
    () => DIP_TECHNIQUES.filter((t) => t.module === 'enhancement'),
    []
  );
  const observationTechs = useMemo(
    () => DIP_TECHNIQUES.filter((t) => t.module === 'observation'),
    []
  );

  const handleSelectTechnique = (id: DipTechniqueId) => {
    const def = DIP_TECHNIQUES.find((t) => t.id === id);
    if (def) setActiveModule(def.module);
    setTechnique(id);
    setErrorMsg(null);
  };

  const handleUploadFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = '';

    const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
    if (!SUPPORTED_IMAGE_EXTS.has(ext) && !file.type.startsWith('image/')) {
      const msg = `Unsupported image format ".${ext || 'unknown'}". Please upload PNG, JPG, JPEG, WEBP, BMP, or GIF.`;
      setErrorMsg(msg);
      pushToast({ title: 'Unsupported Image Format', description: msg, variant: 'destructive' });
      return;
    }

    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = reader.result as string;
      const img = new Image();
      img.onload = () => {
        try {
          const loaded = loadImageElementToImageData(img);
          setOriginalImage(loaded);
          setImageMeta({
            name: file.name,
            source: `Uploaded File (${(file.size / 1024).toFixed(1)} KB)`,
          });
          setErrorMsg(null);
          pushToast({
            title: 'Image Loaded Successfully',
            description: `${file.name} (${loaded.width} × ${loaded.height} px)`,
            variant: 'success',
          });
        } catch (err) {
          const msg = (err as Error).message || 'Failed to decode uploaded image.';
          setErrorMsg(msg);
          pushToast({ title: 'Image Decode Error', description: msg, variant: 'destructive' });
        }
      };
      img.onerror = () => {
        const msg = `The file "${file.name}" appears corrupted or is not a valid readable image.`;
        setErrorMsg(msg);
        pushToast({ title: 'Invalid Image File', description: msg, variant: 'destructive' });
      };
      img.src = dataUrl;
    };
    reader.onerror = () => {
      setErrorMsg('Failed to read selected file from disk.');
    };
    reader.readAsDataURL(file);
  };

  const handleLoadSample = (preset: SamplePresetId, label: string) => {
    const sample = generateSampleImageData(preset);
    setOriginalImage(sample);
    setImageMeta({
      name: `${preset}.png`,
      source: label,
    });
    setErrorMsg(null);
    if (preset === 'noisy_thermal') {
      handleSelectTechnique('median_filter');
    }
    pushToast({ title: 'Sample Loaded', description: label, variant: 'success' });
  };

  const handleReset = () => {
    setParams(DEFAULT_DIP_PARAMS);
    setActiveModule('observation');
    setTechnique('original');
    setErrorMsg(null);
    pushToast({
      title: 'Workspace Reset',
      description: 'Parameters restored to defaults and output reset to Original Image (I).',
      variant: 'default',
    });
  };

  const handleDownloadProcessed = () => {
    const canvas = document.createElement('canvas');
    canvas.width = dipResult.processed.width;
    canvas.height = dipResult.processed.height;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.putImageData(dipResult.processed, 0, 0);

    const baseName = imageMeta.name.replace(/\.[^/.]+$/, '') || 'image';
    const outName = `${baseName}_${technique}.png`;

    canvas.toBlob((blob) => {
      if (!blob) return;
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = outName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      pushToast({
        title: 'Processed Image Downloaded',
        description: `Saved ${outName}`,
        variant: 'success',
      });
    }, 'image/png');
  };

  const handleCopyMatlabCmd = async () => {
    try {
      await navigator.clipboard.writeText(dipResult.matlabCommand);
      setCopiedCmd(true);
      setTimeout(() => setCopiedCmd(false), 1800);
    } catch {
      // ignore clipboard denial
    }
  };

  const updateParam = <K extends keyof DipParams>(key: K, value: DipParams[K]) => {
    setParams((prev) => ({ ...prev, [key]: value }));
  };

  return (
    <div className="space-y-5">
      {/* Page Header & Primary Action Bar */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-display text-2xl font-bold flex items-center gap-2">
              <FlaskConical className="h-6 w-6 text-emerald-400" />
              <span>MATLAB-Style Digital Image Processing Lab</span>
            </h1>
            <Badge variant="default">DIP Toolbox v2.0</Badge>
          </div>
          <p className="text-xs text-muted-foreground mt-1">
            Interactive Image Enhancement (12 filters/transforms) & Image Observation / Analysis (edges, channels, histograms, Otsu & noise estimation).
          </p>
        </div>

        {/* Upload, Reset & Download Actions */}
        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".png,.jpg,.jpeg,.webp,.bmp,.gif,image/*"
            onChange={handleUploadFile}
            className="hidden"
          />
          <Button type="button" onClick={() => fileInputRef.current?.click()}>
            <Upload className="h-4 w-4" />
            <span>Upload Image</span>
          </Button>

          <Button type="button" variant="outline" onClick={handleReset}>
            <RotateCcw className="h-4 w-4" />
            <span>Reset</span>
          </Button>

          <Button type="button" variant="secondary" onClick={handleDownloadProcessed}>
            <Download className="h-4 w-4 text-emerald-400" />
            <span>Download Processed</span>
          </Button>
        </div>
      </div>

      {/* Error Alert Banner */}
      {errorMsg && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-xs text-red-300 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-red-400 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="text-red-300 hover:text-white underline text-[11px]"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Sample Loader + Image Preview Metadata Strip */}
      <Card className="glass-card">
        <CardContent className="p-3.5 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="h-9 w-9 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
              <FileImage className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="text-xs font-semibold truncate flex items-center gap-2">
                <span>{imageMeta.name}</span>
                <Badge variant="secondary">
                  {originalImage.width} × {originalImage.height} × {dipResult.origStats.isGrayscale ? 1 : 3}
                </Badge>
              </div>
              <div className="text-[11px] text-muted-foreground truncate">
                Source: {imageMeta.source} • Original matrix preserved read-only
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-muted-foreground mr-1">Load Sample:</span>
            <button
              type="button"
              onClick={() => handleLoadSample('wildlife_twilight', 'Wildlife Twilight (Low-Light)')}
              className="px-2.5 py-1 rounded-md border border-border hover:border-emerald-500/40 hover:bg-secondary/70 transition"
            >
              Wildlife Twilight
            </button>
            <button
              type="button"
              onClick={() => handleLoadSample('edge_calibration', 'DIP Calibration Chart')}
              className="px-2.5 py-1 rounded-md border border-border hover:border-emerald-500/40 hover:bg-secondary/70 transition"
            >
              Edge Calibration
            </button>
            <button
              type="button"
              onClick={() => handleLoadSample('noisy_thermal', 'Noisy Thermal Frame (Salt & Pepper)')}
              className="px-2.5 py-1 rounded-md border border-border hover:border-emerald-500/40 hover:bg-secondary/70 transition"
            >
              Noisy Thermal
            </button>
          </div>
        </CardContent>
      </Card>

      {/* Main Split: Left MATLAB Control Panel + Right Interactive Figures */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        {/* LEFT SIDEBAR CONTROLS (Modules, Dropdown, Parameters) */}
        <Card className="glass-card xl:col-span-4">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="text-sm flex items-center gap-2">
                <Sliders className="h-4 w-4 text-emerald-400" />
                <span>DIP Toolbox Controls</span>
              </CardTitle>
              <Badge variant="outline">
                {activeModule === 'enhancement' ? 'Enhancement' : 'Observation'}
              </Badge>
            </div>
            <CardDescription>
              Select a module, choose a MATLAB processing technique, and tune parameters in real time.
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            {/* Module Switcher Tabs */}
            <div className="grid grid-cols-2 gap-1.5 bg-secondary/70 p-1 rounded-xl text-xs">
              <button
                type="button"
                onClick={() => {
                  setActiveModule('enhancement');
                  if (activeTechDef.module !== 'enhancement') {
                    setTechnique('gamma');
                  }
                }}
                className={`flex items-center justify-center gap-1.5 py-2 px-2 rounded-lg font-medium transition ${
                  activeModule === 'enhancement'
                    ? 'bg-emerald-600 text-white shadow'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>Enhancement (12)</span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setActiveModule('observation');
                  if (activeTechDef.module !== 'observation') {
                    setTechnique('grayscale');
                  }
                }}
                className={`flex items-center justify-center gap-1.5 py-2 px-2 rounded-lg font-medium transition ${
                  activeModule === 'observation'
                    ? 'bg-emerald-600 text-white shadow'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Eye className="h-3.5 w-3.5" />
                <span>Observation (11)</span>
              </button>
            </div>

            {/* Technique Selection Dropdown */}
            <div className="space-y-1.5">
              <label
                htmlFor="dip-technique-select"
                className="text-[11px] font-mono-tech uppercase text-muted-foreground block"
              >
                Processing Technique Selection
              </label>
              <select
                id="dip-technique-select"
                value={technique}
                onChange={(e) => handleSelectTechnique(e.target.value as DipTechniqueId)}
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs font-medium text-foreground focus:outline-none focus:ring-2 focus:ring-emerald-500"
              >
                <optgroup label="1. Image Enhancement Module">
                  {enhancementTechs.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </optgroup>
                <optgroup label="2. Image Observation & Analysis Module">
                  {observationTechs.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </optgroup>
              </select>
            </div>

            {/* Quick-Select Pills for Active Module */}
            <div className="space-y-1.5">
              <div className="text-[11px] font-mono-tech uppercase text-muted-foreground">
                Quick Select ({activeModule === 'enhancement' ? 'Enhancement' : 'Observation'})
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(activeModule === 'enhancement' ? enhancementTechs : observationTechs).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => handleSelectTechnique(t.id)}
                    className={`px-2 py-1 rounded-md text-[11px] border transition text-left ${
                      technique === t.id
                        ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-semibold'
                        : 'border-border/80 bg-secondary/40 text-muted-foreground hover:text-foreground hover:bg-secondary'
                    }`}
                  >
                    {t.name.replace(' Transformation', '').replace(' Filtering', '').replace('Image ', '')}
                  </button>
                ))}
              </div>
            </div>

            {/* Active Technique Info Box */}
            <div className="rounded-xl border border-border/70 bg-secondary/40 p-3 space-y-1.5 text-xs">
              <div className="font-semibold text-foreground">{activeTechDef.name}</div>
              <p className="text-[11px] text-muted-foreground leading-relaxed">{activeTechDef.shortDesc}</p>
              <div className="pt-1 text-[10px] font-mono-tech text-emerald-400 break-words">
                Formula: {activeTechDef.formula}
              </div>
            </div>

            {/* Dynamic Parameter Controls */}
            <div className="rounded-xl border border-border/70 bg-background/50 p-3.5 space-y-3 text-xs">
              <div className="text-[11px] font-mono-tech uppercase text-muted-foreground flex items-center gap-1.5">
                <Activity className="h-3.5 w-3.5 text-emerald-400" />
                <span>Parameters</span>
              </div>

              {technique === 'log' && (
                <SliderField
                  label="Gain Constant (c)"
                  value={params.logGain}
                  min={0.4}
                  max={2.5}
                  step={0.05}
                  display={params.logGain.toFixed(2)}
                  onChange={(v) => updateParam('logGain', v)}
                />
              )}

              {technique === 'gamma' && (
                <SliderField
                  label="Gamma Exponent (γ)"
                  value={params.gamma}
                  min={0.15}
                  max={3.0}
                  step={0.05}
                  display={params.gamma.toFixed(2)}
                  onChange={(v) => updateParam('gamma', v)}
                />
              )}

              {technique === 'contrast_stretch' && (
                <>
                  <SliderField
                    label="Low Percentile Cutoff"
                    value={params.contrastLowPct}
                    min={0}
                    max={25}
                    step={1}
                    display={`${params.contrastLowPct}%`}
                    onChange={(v) => updateParam('contrastLowPct', Math.min(v, params.contrastHighPct - 5))}
                  />
                  <SliderField
                    label="High Percentile Cutoff"
                    value={params.contrastHighPct}
                    min={75}
                    max={100}
                    step={1}
                    display={`${params.contrastHighPct}%`}
                    onChange={(v) => updateParam('contrastHighPct', Math.max(v, params.contrastLowPct + 5))}
                  />
                </>
              )}

              {(technique === 'smoothing' ||
                technique === 'mean_filter' ||
                technique === 'median_filter' ||
                technique === 'gaussian_filter' ||
                technique === 'high_pass_filter') && (
                <div className="space-y-1.5">
                  <div className="flex justify-between text-[11px]">
                    <span>Kernel Size [k × k]</span>
                    <span className="font-mono-tech text-emerald-400">{params.kernelSize}×{params.kernelSize}</span>
                  </div>
                  <div className="grid grid-cols-3 gap-1.5">
                    {([3, 5, 7] as const).map((k) => (
                      <button
                        key={k}
                        type="button"
                        onClick={() => updateParam('kernelSize', k)}
                        className={`py-1.5 rounded-md border font-mono-tech text-[11px] transition ${
                          params.kernelSize === k
                            ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-semibold'
                            : 'border-border hover:bg-secondary'
                        }`}
                      >
                        {k}×{k}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {(technique === 'gaussian_filter' ||
                technique === 'sharpening' ||
                technique === 'high_pass_filter' ||
                technique === 'canny_edge') && (
                <SliderField
                  label="Gaussian Sigma (σ)"
                  value={params.gaussianSigma}
                  min={0.5}
                  max={3.5}
                  step={0.1}
                  display={params.gaussianSigma.toFixed(1)}
                  onChange={(v) => updateParam('gaussianSigma', v)}
                />
              )}

              {technique === 'sharpening' && (
                <SliderField
                  label="Sharpening Amount (α)"
                  value={params.sharpenAmount}
                  min={0.2}
                  max={3.0}
                  step={0.1}
                  display={params.sharpenAmount.toFixed(1)}
                  onChange={(v) => updateParam('sharpenAmount', v)}
                />
              )}

              {technique === 'laplacian_filter' && (
                <div className="space-y-1.5">
                  <span className="text-[11px]">Laplacian Mode</span>
                  <div className="grid grid-cols-2 gap-1.5">
                    {(
                      [
                        { id: 'sharpen', label: 'Composite (I - ∇²I)' },
                        { id: 'edge', label: 'Edge Response |∇²I|' },
                      ] as const
                    ).map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => updateParam('laplacianMode', m.id)}
                        className={`py-1.5 px-2 rounded-md border text-[11px] transition ${
                          params.laplacianMode === m.id
                            ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-semibold'
                            : 'border-border hover:bg-secondary'
                        }`}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {technique === 'high_pass_filter' && (
                <SliderField
                  label="High-Frequency Boost (k)"
                  value={params.highPassBoost}
                  min={0.4}
                  max={3.0}
                  step={0.1}
                  display={params.highPassBoost.toFixed(1)}
                  onChange={(v) => updateParam('highPassBoost', v)}
                />
              )}

              {technique === 'rgb_channels' && (
                <>
                  <div className="space-y-1.5">
                    <span className="text-[11px]">Channel View</span>
                    <div className="grid grid-cols-2 gap-1.5">
                      {(
                        [
                          { id: 'all_split', label: '2×2 Montage' },
                          { id: 'red', label: 'Red I(:,:,1)' },
                          { id: 'green', label: 'Green I(:,:,2)' },
                          { id: 'blue', label: 'Blue I(:,:,3)' },
                        ] as const
                      ).map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => updateParam('rgbChannel', c.id)}
                          className={`py-1.5 px-2 rounded-md border text-[11px] transition ${
                            params.rgbChannel === c.id
                              ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-semibold'
                              : 'border-border hover:bg-secondary'
                          }`}
                        >
                          {c.label}
                        </button>
                      ))}
                    </div>
                  </div>
                  <label className="flex items-center justify-between gap-2 pt-1 cursor-pointer">
                    <span className="text-[11px]">Render with Spectral Color Tint</span>
                    <input
                      type="checkbox"
                      checked={params.rgbTinted}
                      onChange={(e) => updateParam('rgbTinted', e.target.checked)}
                      className="accent-emerald-500 h-4 w-4"
                    />
                  </label>
                </>
              )}

              {(technique === 'sobel_edge' || technique === 'prewitt_edge') && (
                <SliderField
                  label="Gradient Threshold (0 = continuous)"
                  value={params.edgeThreshold}
                  min={0}
                  max={180}
                  step={5}
                  display={params.edgeThreshold === 0 ? 'Continuous' : `${params.edgeThreshold}`}
                  onChange={(v) => updateParam('edgeThreshold', v)}
                />
              )}

              {technique === 'canny_edge' && (
                <>
                  <SliderField
                    label="Low Hysteresis Threshold"
                    value={params.cannyLow}
                    min={5}
                    max={140}
                    step={5}
                    display={`${params.cannyLow}`}
                    onChange={(v) => updateParam('cannyLow', Math.min(v, params.cannyHigh - 5))}
                  />
                  <SliderField
                    label="High Hysteresis Threshold"
                    value={params.cannyHigh}
                    min={20}
                    max={230}
                    step={5}
                    display={`${params.cannyHigh}`}
                    onChange={(v) => updateParam('cannyHigh', Math.max(v, params.cannyLow + 5))}
                  />
                </>
              )}

              {(technique === 'thresholding' || technique === 'binary') && (
                <>
                  <div className="space-y-1.5">
                    <span className="text-[11px]">Threshold Strategy</span>
                    <div className="grid grid-cols-2 gap-1.5">
                      {(
                        [
                          { id: 'otsu', label: `Auto Otsu (T=${dipResult.origStats.otsuThreshold})` },
                          { id: 'manual', label: 'Manual Threshold' },
                        ] as const
                      ).map((m) => (
                        <button
                          key={m.id}
                          type="button"
                          onClick={() => updateParam('thresholdMode', m.id)}
                          className={`py-1.5 px-2 rounded-md border text-[11px] transition ${
                            params.thresholdMode === m.id
                              ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-semibold'
                              : 'border-border hover:bg-secondary'
                          }`}
                        >
                          {m.label}
                        </button>
                      ))}
                    </div>
                  </div>
                  {params.thresholdMode === 'manual' && (
                    <SliderField
                      label="Manual Threshold (T)"
                      value={params.manualThreshold}
                      min={0}
                      max={255}
                      step={1}
                      display={`${params.manualThreshold}`}
                      onChange={(v) => updateParam('manualThreshold', v)}
                    />
                  )}
                  <label className="flex items-center justify-between gap-2 pt-1 cursor-pointer">
                    <span className="text-[11px]">Invert Binary Polarity (~BW)</span>
                    <input
                      type="checkbox"
                      checked={params.binaryInvert}
                      onChange={(e) => updateParam('binaryInvert', e.target.checked)}
                      className="accent-emerald-500 h-4 w-4"
                    />
                  </label>
                </>
              )}

              {technique === 'noise_observation' && (
                <>
                  <div className="space-y-1.5">
                    <span className="text-[11px]">Observation Mode</span>
                    <div className="grid grid-cols-2 gap-1.5">
                      {(
                        [
                          { id: 'residual', label: 'Noise Residual Map' },
                          { id: 'highlighted', label: 'Outlier Overlay' },
                        ] as const
                      ).map((m) => (
                        <button
                          key={m.id}
                          type="button"
                          onClick={() => updateParam('noiseViewMode', m.id)}
                          className={`py-1.5 px-2 rounded-md border text-[11px] transition ${
                            params.noiseViewMode === m.id
                              ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-semibold'
                              : 'border-border hover:bg-secondary'
                          }`}
                        >
                          {m.label}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <span className="text-[11px]">Test Noise Injection (Optional)</span>
                    <div className="grid grid-cols-3 gap-1">
                      {(
                        [
                          { id: 'none', label: 'None' },
                          { id: 'salt_pepper', label: 'Salt & Pep' },
                          { id: 'gaussian', label: 'Gaussian' },
                        ] as const
                      ).map((m) => (
                        <button
                          key={m.id}
                          type="button"
                          onClick={() => updateParam('noiseTestInjection', m.id)}
                          className={`py-1 px-1.5 rounded-md border text-[10px] transition ${
                            params.noiseTestInjection === m.id
                              ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400 font-semibold'
                              : 'border-border hover:bg-secondary'
                          }`}
                        >
                          {m.label}
                        </button>
                      ))}
                    </div>
                  </div>
                  {params.noiseTestInjection !== 'none' && (
                    <SliderField
                      label="Simulated Noise Density"
                      value={params.noiseDensity}
                      min={0.01}
                      max={0.15}
                      step={0.01}
                      display={`${Math.round(params.noiseDensity * 100)}%`}
                      onChange={(v) => updateParam('noiseDensity', v)}
                    />
                  )}
                </>
              )}

              {(technique === 'negative' ||
                technique === 'histeq' ||
                technique === 'original' ||
                technique === 'grayscale' ||
                technique === 'histogram_analysis' ||
                technique === 'intensity_distribution') && (
                <p className="text-[11px] text-muted-foreground">
                  Automatic deterministic transform — no extra tuning parameters required. Use Before / After Wipe or Histogram Analysis below to inspect results.
                </p>
              )}
            </div>
          </CardContent>
        </Card>

        {/* RIGHT WORKSPACE: Canvas Viewer + MATLAB Command Strip */}
        <div className="xl:col-span-8 space-y-4">
          <DipCanvasViewer
            originalImage={dipResult.activeInputImage}
            processedImage={dipResult.processed}
            techniqueName={activeTechDef.name}
            viewMode={viewMode}
            onChangeViewMode={setViewMode}
          />

          {/* MATLAB Command Window Strip */}
          <div className="rounded-xl border border-border/80 bg-[#070b14] p-3.5 shadow-lg space-y-2">
            <div className="flex items-center justify-between gap-2 text-[11px] font-mono-tech text-muted-foreground">
              <div className="flex items-center gap-2">
                <Terminal className="h-3.5 w-3.5 text-emerald-400" />
                <span>MATLAB Command Window Equivalent</span>
              </div>
              <button
                type="button"
                onClick={handleCopyMatlabCmd}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border hover:bg-secondary text-foreground transition"
              >
                {copiedCmd ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                <span>{copiedCmd ? 'Copied' : 'Copy'}</span>
              </button>
            </div>
            <pre className="font-mono-tech text-xs text-emerald-400 overflow-x-auto whitespace-pre-wrap">
              &gt;&gt; {dipResult.matlabCommand}
            </pre>
            <div className="text-[11px] text-slate-400">{dipResult.notes}</div>
          </div>
        </div>
      </div>

      {/* Histogram & Workspace Statistical Analysis Section */}
      <DipHistogramPanel
        origHist={dipResult.origHistogram}
        procHist={dipResult.procHistogram}
        origStats={dipResult.origStats}
        procStats={dipResult.procStats}
        comparison={dipResult.comparison}
        computedThreshold={dipResult.computedThreshold}
      />
    </div>
  );
}

interface SliderFieldProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  display: string;
  onChange: (val: number) => void;
}

function SliderField({ label, value, min, max, step, display, onChange }: SliderFieldProps) {
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-[11px]">
        <span>{label}</span>
        <span className="font-mono-tech font-semibold text-emerald-400">{display}</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full accent-emerald-500"
      />
    </div>
  );
}
