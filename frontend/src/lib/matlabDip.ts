/**
 * MATLAB-Style Digital Image Processing (DIP) Engine
 *
 * Pure TypeScript / TypedArray implementations compatible with MATLAB Image Processing Toolbox semantics:
 *  - Image Enhancement (12 techniques): Negative, Log, Power-Law (Gamma), Histogram Equalization,
 *    Contrast Stretching, Image Smoothing, Mean, Median, Gaussian, Image Sharpening, Laplacian, High-Pass.
 *  - Image Observation & Analysis (11 techniques): Original, Grayscale, RGB Channels, Histogram Analysis,
 *    Intensity Distribution, Sobel Edge, Prewitt Edge, Canny Edge, Thresholding, Binary Conversion, Noise Observation.
 *
 * Original ImageData is never mutated; every operation produces a fresh ImageData of matching dimensions.
 */

export type DipModuleCategory = 'enhancement' | 'observation';

export type DipTechniqueId =
  // 1. Image Enhancement Module (12)
  | 'negative'
  | 'log'
  | 'gamma'
  | 'histeq'
  | 'contrast_stretch'
  | 'smoothing'
  | 'mean_filter'
  | 'median_filter'
  | 'gaussian_filter'
  | 'sharpening'
  | 'laplacian_filter'
  | 'high_pass_filter'
  // 2. Image Observation & Analysis Module (11)
  | 'original'
  | 'grayscale'
  | 'rgb_channels'
  | 'histogram_analysis'
  | 'intensity_distribution'
  | 'sobel_edge'
  | 'prewitt_edge'
  | 'canny_edge'
  | 'thresholding'
  | 'binary'
  | 'noise_observation';

export interface DipParams {
  logGain: number;             // Log transformation c multiplier (0.5 - 3.0)
  gamma: number;               // Power-law gamma exponent (0.15 - 3.5)
  contrastLowPct: number;      // Contrast stretch lower percentile (0 - 25)
  contrastHighPct: number;     // Contrast stretch upper percentile (75 - 100)
  kernelSize: 3 | 5 | 7;       // Spatial filter kernel size (3x3, 5x5, 7x7)
  gaussianSigma: number;       // Gaussian std dev (0.5 - 3.5)
  sharpenAmount: number;       // Unsharp mask strength (0.2 - 3.0)
  laplacianMode: 'sharpen' | 'edge'; // Composite sharpened vs pure Laplacian response
  highPassBoost: number;       // High-pass boost factor (0.5 - 3.0)
  rgbChannel: 'all_split' | 'red' | 'green' | 'blue'; // RGB channel view mode
  rgbTinted: boolean;          // Render isolated channel with color tint vs grayscale intensity
  edgeThreshold: number;       // Sobel / Prewitt threshold (0 - 255)
  cannyLow: number;            // Canny low hysteresis threshold (5 - 150)
  cannyHigh: number;           // Canny high hysteresis threshold (20 - 250)
  thresholdMode: 'otsu' | 'manual';
  manualThreshold: number;     // Manual threshold T (0 - 255)
  binaryInvert: boolean;       // Invert foreground/background binary polarity
  noiseTestInjection: 'none' | 'salt_pepper' | 'gaussian'; // Optional noise simulation on input
  noiseDensity: number;        // Noise intensity (0.01 - 0.15)
  noiseViewMode: 'residual' | 'highlighted'; // Noise observation visualization
}

export const DEFAULT_DIP_PARAMS: DipParams = {
  logGain: 1.0,
  gamma: 0.65,
  contrastLowPct: 2,
  contrastHighPct: 98,
  kernelSize: 3,
  gaussianSigma: 1.2,
  sharpenAmount: 1.2,
  laplacianMode: 'sharpen',
  highPassBoost: 1.5,
  rgbChannel: 'all_split',
  rgbTinted: true,
  edgeThreshold: 55,
  cannyLow: 35,
  cannyHigh: 95,
  thresholdMode: 'otsu',
  manualThreshold: 128,
  binaryInvert: false,
  noiseTestInjection: 'none',
  noiseDensity: 0.04,
  noiseViewMode: 'residual',
};

export interface TechniqueDefinition {
  id: DipTechniqueId;
  module: DipModuleCategory;
  name: string;
  matlabFn: string;
  shortDesc: string;
  formula: string;
}

export const DIP_TECHNIQUES: TechniqueDefinition[] = [
  // Module 1: Image Enhancement (12)
  {
    id: 'negative',
    module: 'enhancement',
    name: 'Image Negative Transformation',
    matlabFn: 'imcomplement(I)',
    shortDesc: 'Inverts intensity levels to reveal details embedded in dark regions.',
    formula: 's = (L - 1) - r = 255 - r',
  },
  {
    id: 'log',
    module: 'enhancement',
    name: 'Log Transformation',
    matlabFn: 'c * log(1 + im2double(I))',
    shortDesc: 'Expands dark pixel values while compressing bright high-intensity ranges.',
    formula: 's = c · log(1 + r) normalized to [0, 255]',
  },
  {
    id: 'gamma',
    module: 'enhancement',
    name: 'Power-Law (Gamma) Transformation',
    matlabFn: 'imadjust(I, [], [], gamma)',
    shortDesc: 'Non-linear luminance calibration (γ < 1 brightens shadows; γ > 1 deepens contrast).',
    formula: 's = 255 · (r / 255)^γ',
  },
  {
    id: 'histeq',
    module: 'enhancement',
    name: 'Histogram Equalization',
    matlabFn: 'histeq(I)',
    shortDesc: 'Redistributes luminance probabilities via CDF to maximize global contrast.',
    formula: 's_k = round((L - 1) · Σ_{j=0..k} p(r_j))',
  },
  {
    id: 'contrast_stretch',
    module: 'enhancement',
    name: 'Contrast Stretching',
    matlabFn: 'imadjust(I, stretchlim(I, [low high]))',
    shortDesc: 'Linearly maps [r_min, r_max] percentile bounds across full [0, 255] dynamic range.',
    formula: 's = 255 · clip((r - r_low) / (r_high - r_low), 0, 1)',
  },
  {
    id: 'smoothing',
    module: 'enhancement',
    name: 'Image Smoothing',
    matlabFn: "imfilter(I, fspecial('average', k), 'replicate')",
    shortDesc: 'Spatial neighborhood smoothing to suppress high-frequency texture and noise.',
    formula: 'g(x,y) = (1 / k²) · Σ f(x+i, y+j)',
  },
  {
    id: 'mean_filter',
    module: 'enhancement',
    name: 'Mean Filtering',
    matlabFn: "imfilter(I, ones(k)/k^2, 'replicate')",
    shortDesc: 'Uniform box averaging kernel reducing random Gaussian noise variance.',
    formula: 'μ(x,y) = mean(N_{k×k}(x,y))',
  },
  {
    id: 'median_filter',
    module: 'enhancement',
    name: 'Median Filtering',
    matlabFn: 'medfilt2(I, [k k])',
    shortDesc: 'Non-linear rank-order filter ideal for removing salt-and-pepper noise while preserving edges.',
    formula: 'g(x,y) = median(N_{k×k}(x,y))',
  },
  {
    id: 'gaussian_filter',
    module: 'enhancement',
    name: 'Gaussian Filtering',
    matlabFn: 'imgaussfilt(I, sigma)',
    shortDesc: 'Weighted bell-curve smoothing controlled by standard deviation σ.',
    formula: 'G(u,v) = exp(-(u² + v²) / (2σ²)) / (2πσ²)',
  },
  {
    id: 'sharpening',
    module: 'enhancement',
    name: 'Image Sharpening',
    matlabFn: "imsharpen(I, 'Amount', alpha)",
    shortDesc: 'Unsharp masking enhancing edges and fine wildlife textures.',
    formula: 'g = I + α · (I - G_σ * I)',
  },
  {
    id: 'laplacian_filter',
    module: 'enhancement',
    name: 'Laplacian Filtering',
    matlabFn: "imfilter(I, fspecial('laplacian'))",
    shortDesc: 'Second-order isotropic derivative filter emphasizing fine discontinuities & sharpness.',
    formula: '∇²f = f(x+1,y)+f(x-1,y)+f(x,y+1)+f(x,y-1)-4f(x,y)',
  },
  {
    id: 'high_pass_filter',
    module: 'enhancement',
    name: 'High-Pass Filtering',
    matlabFn: 'I - imgaussfilt(I, sigma)',
    shortDesc: 'Extracts or boosts high-frequency edges and structural boundaries while attenuating low frequencies.',
    formula: 'H_hp = I + k · (I - I_lowpass)',
  },

  // Module 2: Image Observation & Analysis (11)
  {
    id: 'original',
    module: 'observation',
    name: 'Original Image Display',
    matlabFn: 'imshow(I)',
    shortDesc: 'Unmodified input image baseline with full pixel & resolution inspection.',
    formula: 'I_out = I (identity)',
  },
  {
    id: 'grayscale',
    module: 'observation',
    name: 'Grayscale Image Conversion',
    matlabFn: 'rgb2gray(I)',
    shortDesc: 'Converts RGB input into single luminance plane using ITU-R BT.601 weights.',
    formula: 'Y = 0.2989·R + 0.5870·G + 0.1140·B',
  },
  {
    id: 'rgb_channels',
    module: 'observation',
    name: 'RGB Channel Observation',
    matlabFn: 'R = I(:,:,1); G = I(:,:,2); B = I(:,:,3);',
    shortDesc: 'Inspects Red, Green, and Blue spectral planes individually or in a 2×2 MATLAB montage.',
    formula: 'I_R = I(:,:,1), I_G = I(:,:,2), I_B = I(:,:,3)',
  },
  {
    id: 'histogram_analysis',
    module: 'observation',
    name: 'Image Histogram Analysis',
    matlabFn: 'imhist(I)',
    shortDesc: 'Analyzes tonal distribution across 0–255 bins with quantile range overlay.',
    formula: 'h(r_k) = n_k (pixel count at intensity k)',
  },
  {
    id: 'intensity_distribution',
    module: 'observation',
    name: 'Intensity Distribution Analysis',
    matlabFn: 'colormap(jet); imagesc(rgb2gray(I));',
    shortDesc: 'Visualizes spatial luminance distribution using a calibrated false-color thermal/jet intensity map.',
    formula: 'JetLUT(round(Y(x,y))) — Low (Blue) to High (Red)',
  },
  {
    id: 'sobel_edge',
    module: 'observation',
    name: 'Edge Detection using Sobel',
    matlabFn: "edge(rgb2gray(I), 'sobel', thresh)",
    shortDesc: 'First-order gradient operator weighted toward center pixels for noise-resilient edges.',
    formula: '|G| = sqrt(Gx² + Gy²) ≥ T',
  },
  {
    id: 'prewitt_edge',
    module: 'observation',
    name: 'Edge Detection using Prewitt',
    matlabFn: "edge(rgb2gray(I), 'prewitt', thresh)",
    shortDesc: 'Uniform 3×3 directional compass gradient operator for horizontal & vertical boundaries.',
    formula: '|G| = sqrt((Px * I)² + (Py * I)²) ≥ T',
  },
  {
    id: 'canny_edge',
    module: 'observation',
    name: 'Edge Detection using Canny',
    matlabFn: "edge(rgb2gray(I), 'canny', [low high])",
    shortDesc: 'Optimal multi-stage edge detector: Gaussian smooth, NMS thinning & hysteresis linking.',
    formula: 'Gaussian → Sobel → NMS → Double-Threshold Hysteresis',
  },
  {
    id: 'thresholding',
    module: 'observation',
    name: 'Image Thresholding',
    matlabFn: 'level = graythresh(I); im2bw(I, level)',
    shortDesc: 'Segments foreground from background using automatic Otsu optimal threshold or manual T.',
    formula: 'g(x,y) = 255 if Y(x,y) ≥ T else 0',
  },
  {
    id: 'binary',
    module: 'observation',
    name: 'Binary Image Conversion',
    matlabFn: 'BW = imbinarize(rgb2gray(I))',
    shortDesc: 'Converts luminance plane to pure 1-bit logical mask with polarity control.',
    formula: 'BW(x,y) ∈ {0, 1} scaled to {0, 255}',
  },
  {
    id: 'noise_observation',
    module: 'observation',
    name: 'Noise Detection and Observation',
    matlabFn: 'est_sigma = estimateNoise(I); residual = abs(I - medfilt2(I))',
    shortDesc: 'Estimates noise floor σ via Immerkaer Laplacian operator & visualizes spatial noise residuals.',
    formula: 'σ̂ = sqrt(π/2) · Σ|L_noise * I| / (6·(W-2)·(H-2))',
  },
];

export interface HistogramData {
  red: number[];
  green: number[];
  blue: number[];
  luminance: number[];
}

export interface ImageStats {
  width: number;
  height: number;
  pixelCount: number;
  min: number;
  max: number;
  mean: number;
  std: number;
  median: number;
  entropy: number;
  isGrayscale: boolean;
  estimatedNoiseSigma: number;
  impulseNoisePct: number;
  otsuThreshold: number;
  foregroundPct: number;
}

export interface ComparisonMetrics {
  mse: number;
  psnr: number | null; // null if MSE === 0 (identical images)
  meanAbsDiff: number;
}

export interface DipResult {
  processed: ImageData;
  matlabCommand: string;
  notes: string;
  computedThreshold?: number;
  origStats: ImageStats;
  procStats: ImageStats;
  origHistogram: HistogramData;
  procHistogram: HistogramData;
  comparison: ComparisonMetrics;
  activeInputImage: ImageData; // Same as original unless test noise injection is enabled
}

// ============================================================================
// Utility helpers
// ============================================================================

function clampByte(v: number): number {
  return v < 0 ? 0 : v > 255 ? 255 : Math.round(v);
}

function getPixelIdx(x: number, y: number, w: number, h: number): number {
  const cx = x < 0 ? 0 : x >= w ? w - 1 : x;
  const cy = y < 0 ? 0 : y >= h ? h - 1 : y;
  return (cy * w + cx) * 4;
}

function getGrayIdx(x: number, y: number, w: number, h: number): number {
  const cx = x < 0 ? 0 : x >= w ? w - 1 : x;
  const cy = y < 0 ? 0 : y >= h ? h - 1 : y;
  return cy * w + cx;
}

export function cloneImageData(src: ImageData): ImageData {
  return new ImageData(new Uint8ClampedArray(src.data), src.width, src.height);
}

export function toGrayArray(src: ImageData): Uint8ClampedArray {
  const { width: w, height: h, data } = src;
  const gray = new Uint8ClampedArray(w * h);
  for (let i = 0, j = 0; i < data.length; i += 4, j++) {
    gray[j] = clampByte(0.2989 * data[i] + 0.5870 * data[i + 1] + 0.1140 * data[i + 2]);
  }
  return gray;
}

function grayToImageData(gray: Uint8ClampedArray, w: number, h: number, srcAlpha?: Uint8ClampedArray): ImageData {
  const out = new Uint8ClampedArray(w * h * 4);
  for (let j = 0, i = 0; j < gray.length; j++, i += 4) {
    const v = gray[j];
    out[i] = v;
    out[i + 1] = v;
    out[i + 2] = v;
    out[i + 3] = srcAlpha ? srcAlpha[i + 3] : 255;
  }
  return new ImageData(out, w, h);
}

/**
 * Deterministic PRNG for reproducible test noise injection
 */
function mulberry32(seed: number) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function injectTestNoise(src: ImageData, mode: 'none' | 'salt_pepper' | 'gaussian', density: number): ImageData {
  if (mode === 'none') return src;
  const out = cloneImageData(src);
  const d = out.data;
  const rand = mulberry32(4219);

  if (mode === 'salt_pepper') {
    for (let i = 0; i < d.length; i += 4) {
      const r = rand();
      if (r < density * 0.5) {
        d[i] = d[i + 1] = d[i + 2] = 0;
      } else if (r < density) {
        d[i] = d[i + 1] = d[i + 2] = 255;
      }
    }
  } else {
    // Gaussian additive noise via Box-Muller
    const sigma = density * 380; // ~15-55 intensity std dev
    for (let i = 0; i < d.length; i += 4) {
      const u1 = Math.max(1e-6, rand());
      const u2 = rand();
      const z = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2) * sigma;
      d[i] = clampByte(d[i] + z);
      d[i + 1] = clampByte(d[i + 1] + z);
      d[i + 2] = clampByte(d[i + 2] + z);
    }
  }
  return out;
}

// ============================================================================
// Statistics, Histograms & Otsu Threshold
// ============================================================================

export function computeHistogram(img: ImageData): HistogramData {
  const red = new Array<number>(256).fill(0);
  const green = new Array<number>(256).fill(0);
  const blue = new Array<number>(256).fill(0);
  const luminance = new Array<number>(256).fill(0);

  const d = img.data;
  for (let i = 0; i < d.length; i += 4) {
    const r = d[i];
    const g = d[i + 1];
    const b = d[i + 2];
    const y = Math.min(255, Math.round(0.2989 * r + 0.5870 * g + 0.1140 * b));
    red[r]++;
    green[g]++;
    blue[b]++;
    luminance[y]++;
  }

  return { red, green, blue, luminance };
}

export function computeOtsuThreshold(lumHist: number[], totalPixels: number): number {
  if (totalPixels === 0) return 128;
  let sum = 0;
  for (let t = 0; t < 256; t++) sum += t * lumHist[t];

  let sumB = 0;
  let wB = 0;
  let maxVar = -1;
  let threshold = 128;

  for (let t = 0; t < 256; t++) {
    wB += lumHist[t];
    if (wB === 0) continue;
    const wF = totalPixels - wB;
    if (wF === 0) break;

    sumB += t * lumHist[t];
    const mB = sumB / wB;
    const mF = (sum - sumB) / wF;
    const betweenVar = wB * wF * (mB - mF) * (mB - mF);
    if (betweenVar > maxVar) {
      maxVar = betweenVar;
      threshold = t;
    }
  }
  return threshold;
}

/**
 * Immerkaer (1996) Fast Noise Variance Estimation using 3x3 Laplacian mask
 * [1 -2 1; -2 4 -2; 1 -2 1]
 */
function estimateImmerkaerNoise(gray: Uint8ClampedArray, w: number, h: number): { sigma: number; impulsePct: number } {
  if (w < 3 || h < 3) return { sigma: 0, impulsePct: 0 };
  let sumAbs = 0;
  let impulseCount = 0;
  const interior = (w - 2) * (h - 2);

  for (let y = 1; y < h - 1; y++) {
    const row = y * w;
    for (let x = 1; x < w - 1; x++) {
      const idx = row + x;
      const c = gray[idx];
      const resp =
        gray[idx - w - 1] -
        2 * gray[idx - w] +
        gray[idx - w + 1] -
        2 * gray[idx - 1] +
        4 * c -
        2 * gray[idx + 1] +
        gray[idx + w - 1] -
        2 * gray[idx + w] +
        gray[idx + w + 1];
      sumAbs += Math.abs(resp);

      // Impulse detection: extreme pixel isolated from 4-neighbors by > 65 intensity
      if (c <= 4 || c >= 251) {
        const avgN = (gray[idx - w] + gray[idx + w] + gray[idx - 1] + gray[idx + 1]) * 0.25;
        if (Math.abs(c - avgN) > 65) {
          impulseCount++;
        }
      }
    }
  }

  const sigma = (sumAbs * Math.sqrt(Math.PI / 2)) / (6 * interior);
  const impulsePct = (impulseCount / interior) * 100;
  return {
    sigma: Number(sigma.toFixed(2)),
    impulsePct: Number(impulsePct.toFixed(2)),
  };
}

export function computeImageStats(img: ImageData, hist?: HistogramData): ImageStats {
  const { width, height, data } = img;
  const pixelCount = width * height;
  const h = hist ?? computeHistogram(img);
  const gray = toGrayArray(img);

  let min = 255;
  let max = 0;
  let sum = 0;
  let isGrayscale = true;

  for (let i = 0, j = 0; i < data.length; i += 4, j++) {
    const y = gray[j];
    if (y < min) min = y;
    if (y > max) max = y;
    sum += y;
    if (isGrayscale && (Math.abs(data[i] - data[i + 1]) > 1 || Math.abs(data[i + 1] - data[i + 2]) > 1)) {
      isGrayscale = false;
    }
  }

  const mean = pixelCount > 0 ? sum / pixelCount : 0;
  let sqSum = 0;
  for (let j = 0; j < gray.length; j++) {
    const diff = gray[j] - mean;
    sqSum += diff * diff;
  }
  const std = pixelCount > 0 ? Math.sqrt(sqSum / pixelCount) : 0;

  // Median & Entropy from luminance histogram
  let cum = 0;
  let median = 0;
  const half = pixelCount / 2;
  let entropy = 0;
  for (let b = 0; b < 256; b++) {
    const count = h.luminance[b];
    if (count > 0) {
      const p = count / pixelCount;
      entropy -= p * Math.log2(p);
    }
    if (cum < half) {
      cum += count;
      if (cum >= half) median = b;
    }
  }

  const otsu = computeOtsuThreshold(h.luminance, pixelCount);
  let fgCount = 0;
  for (let b = otsu; b < 256; b++) fgCount += h.luminance[b];
  const foregroundPct = pixelCount > 0 ? (fgCount / pixelCount) * 100 : 0;

  const noiseEst = estimateImmerkaerNoise(gray, width, height);

  return {
    width,
    height,
    pixelCount,
    min: pixelCount > 0 ? min : 0,
    max: pixelCount > 0 ? max : 0,
    mean: Number(mean.toFixed(2)),
    std: Number(std.toFixed(2)),
    median,
    entropy: Number(entropy.toFixed(3)),
    isGrayscale,
    estimatedNoiseSigma: noiseEst.sigma,
    impulseNoisePct: noiseEst.impulsePct,
    otsuThreshold: otsu,
    foregroundPct: Number(foregroundPct.toFixed(1)),
  };
}

export function computeComparisonMetrics(orig: ImageData, proc: ImageData): ComparisonMetrics {
  const a = orig.data;
  const b = proc.data;
  const n = Math.min(a.length, b.length);
  let sqErr = 0;
  let absErr = 0;
  let channelsCount = 0;

  for (let i = 0; i < n; i += 4) {
    for (let c = 0; c < 3; c++) {
      const diff = a[i + c] - b[i + c];
      sqErr += diff * diff;
      absErr += Math.abs(diff);
      channelsCount++;
    }
  }

  const mse = channelsCount > 0 ? sqErr / channelsCount : 0;
  const meanAbsDiff = channelsCount > 0 ? absErr / channelsCount : 0;
  const psnr = mse <= 1e-6 ? null : Number((10 * Math.log10((255 * 255) / mse)).toFixed(2));

  return {
    mse: Number(mse.toFixed(2)),
    psnr,
    meanAbsDiff: Number(meanAbsDiff.toFixed(2)),
  };
}

// ============================================================================
// Convolution & Filter Kernels
// ============================================================================

function boxFilterRGB(src: ImageData, kernelSize: number): ImageData {
  const { width: w, height: h, data } = src;
  const r = Math.floor(kernelSize / 2);
  const horiz = new Float32Array(w * h * 3);
  const out = new Uint8ClampedArray(w * h * 4);
  const norm = kernelSize;

  // Separable horizontal pass
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let sr = 0, sg = 0, sb = 0;
      for (let dx = -r; dx <= r; dx++) {
        const idx = getPixelIdx(x + dx, y, w, h);
        sr += data[idx];
        sg += data[idx + 1];
        sb += data[idx + 2];
      }
      const p = (y * w + x) * 3;
      horiz[p] = sr / norm;
      horiz[p + 1] = sg / norm;
      horiz[p + 2] = sb / norm;
    }
  }

  // Separable vertical pass
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let sr = 0, sg = 0, sb = 0;
      for (let dy = -r; dy <= r; dy++) {
        const cy = y + dy < 0 ? 0 : y + dy >= h ? h - 1 : y + dy;
        const p = (cy * w + x) * 3;
        sr += horiz[p];
        sg += horiz[p + 1];
        sb += horiz[p + 2];
      }
      const outIdx = (y * w + x) * 4;
      out[outIdx] = clampByte(sr / norm);
      out[outIdx + 1] = clampByte(sg / norm);
      out[outIdx + 2] = clampByte(sb / norm);
      out[outIdx + 3] = data[outIdx + 3];
    }
  }

  return new ImageData(out, w, h);
}

function gaussianKernel1D(size: number, sigma: number): Float32Array {
  const k = new Float32Array(size);
  const r = Math.floor(size / 2);
  const s2 = 2 * sigma * sigma;
  let sum = 0;
  for (let i = -r; i <= r; i++) {
    const val = Math.exp(-(i * i) / s2);
    k[i + r] = val;
    sum += val;
  }
  for (let i = 0; i < size; i++) k[i] /= sum;
  return k;
}

function gaussianFilterRGB(src: ImageData, kernelSize: number, sigma: number): ImageData {
  const { width: w, height: h, data } = src;
  const r = Math.floor(kernelSize / 2);
  const kernel = gaussianKernel1D(kernelSize, Math.max(0.3, sigma));
  const horiz = new Float32Array(w * h * 3);
  const out = new Uint8ClampedArray(w * h * 4);

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let sr = 0, sg = 0, sb = 0;
      for (let dx = -r; dx <= r; dx++) {
        const weight = kernel[dx + r];
        const idx = getPixelIdx(x + dx, y, w, h);
        sr += data[idx] * weight;
        sg += data[idx + 1] * weight;
        sb += data[idx + 2] * weight;
      }
      const p = (y * w + x) * 3;
      horiz[p] = sr;
      horiz[p + 1] = sg;
      horiz[p + 2] = sb;
    }
  }

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let sr = 0, sg = 0, sb = 0;
      for (let dy = -r; dy <= r; dy++) {
        const weight = kernel[dy + r];
        const cy = y + dy < 0 ? 0 : y + dy >= h ? h - 1 : y + dy;
        const p = (cy * w + x) * 3;
        sr += horiz[p] * weight;
        sg += horiz[p + 1] * weight;
        sb += horiz[p + 2] * weight;
      }
      const outIdx = (y * w + x) * 4;
      out[outIdx] = clampByte(sr);
      out[outIdx + 1] = clampByte(sg);
      out[outIdx + 2] = clampByte(sb);
      out[outIdx + 3] = data[outIdx + 3];
    }
  }

  return new ImageData(out, w, h);
}

function medianFilterRGB(src: ImageData, kernelSize: number): ImageData {
  const { width: w, height: h, data } = src;
  const r = Math.floor(kernelSize / 2);
  const winLen = kernelSize * kernelSize;
  const mid = Math.floor(winLen / 2);
  const histR = new Uint16Array(256);
  const histG = new Uint16Array(256);
  const histB = new Uint16Array(256);
  const out = new Uint8ClampedArray(w * h * 4);

  const pickMedian = (hist: Uint16Array): number => {
    let acc = 0;
    for (let v = 0; v < 256; v++) {
      acc += hist[v];
      if (acc > mid) return v;
    }
    return 0;
  };

  for (let y = 0; y < h; y++) {
    histR.fill(0);
    histG.fill(0);
    histB.fill(0);

    // Seed initial window centered at (0, y)
    for (let dy = -r; dy <= r; dy++) {
      for (let dx = -r; dx <= r; dx++) {
        const idx = getPixelIdx(dx, y + dy, w, h);
        histR[data[idx]]++;
        histG[data[idx + 1]]++;
        histB[data[idx + 2]]++;
      }
    }

    for (let x = 0; x < w; x++) {
      const outIdx = (y * w + x) * 4;
      out[outIdx] = pickMedian(histR);
      out[outIdx + 1] = pickMedian(histG);
      out[outIdx + 2] = pickMedian(histB);
      out[outIdx + 3] = data[outIdx + 3];

      // Slide window 1 column right: remove (x - r), add (x + r + 1)
      if (x + 1 < w) {
        const removeX = x - r;
        const addX = x + r + 1;
        for (let dy = -r; dy <= r; dy++) {
          const remIdx = getPixelIdx(removeX, y + dy, w, h);
          histR[data[remIdx]]--;
          histG[data[remIdx + 1]]--;
          histB[data[remIdx + 2]]--;

          const addIdx = getPixelIdx(addX, y + dy, w, h);
          histR[data[addIdx]]++;
          histG[data[addIdx + 1]]++;
          histB[data[addIdx + 2]]++;
        }
      }
    }
  }
  return new ImageData(out, w, h);
}

// ============================================================================
// Edge Operators (Sobel, Prewitt, Canny)
// ============================================================================

function directionalEdge(src: ImageData, mode: 'sobel' | 'prewitt', threshold: number): ImageData {
  const { width: w, height: h, data } = src;
  const gray = toGrayArray(src);
  const out = new Uint8ClampedArray(w * h * 4);
  const s = mode === 'sobel' ? 2 : 1;

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const p00 = gray[getGrayIdx(x - 1, y - 1, w, h)];
      const p01 = gray[getGrayIdx(x, y - 1, w, h)];
      const p02 = gray[getGrayIdx(x + 1, y - 1, w, h)];
      const p10 = gray[getGrayIdx(x - 1, y, w, h)];
      const p12 = gray[getGrayIdx(x + 1, y, w, h)];
      const p20 = gray[getGrayIdx(x - 1, y + 1, w, h)];
      const p21 = gray[getGrayIdx(x, y + 1, w, h)];
      const p22 = gray[getGrayIdx(x + 1, y + 1, w, h)];

      const gx = -p00 + p02 - s * p10 + s * p12 - p20 + p22;
      const gy = -p00 - s * p01 - p02 + p20 + s * p21 + p22;
      const mag = Math.sqrt(gx * gx + gy * gy) / (mode === 'sobel' ? 4 : 3);

      const val = threshold > 0 ? (mag >= threshold ? 255 : 0) : clampByte(mag);
      const outIdx = (y * w + x) * 4;
      out[outIdx] = val;
      out[outIdx + 1] = val;
      out[outIdx + 2] = val;
      out[outIdx + 3] = data[outIdx + 3];
    }
  }
  return new ImageData(out, w, h);
}

function cannyEdge(src: ImageData, lowThresh: number, highThresh: number, sigma: number): ImageData {
  const smoothed = gaussianFilterRGB(src, 5, Math.max(0.8, sigma));
  const { width: w, height: h, data } = smoothed;
  const gray = toGrayArray(smoothed);

  const mag = new Float32Array(w * h);
  const angle = new Float32Array(w * h);

  // 1. Gradient Magnitude & Orientation (Sobel)
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const idx = y * w + x;
      const p00 = gray[idx - w - 1];
      const p01 = gray[idx - w];
      const p02 = gray[idx - w + 1];
      const p10 = gray[idx - 1];
      const p12 = gray[idx + 1];
      const p20 = gray[idx + w - 1];
      const p21 = gray[idx + w];
      const p22 = gray[idx + w + 1];

      const gx = -p00 + p02 - 2 * p10 + 2 * p12 - p20 + p22;
      const gy = -p00 - 2 * p01 - p02 + p20 + 2 * p21 + p22;
      mag[idx] = Math.hypot(gx, gy) * 0.25;
      angle[idx] = Math.atan2(gy, gx);
    }
  }

  // 2. Non-Maximum Suppression
  const nms = new Float32Array(w * h);
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const idx = y * w + x;
      const m = mag[idx];
      if (m === 0) continue;

      let deg = (angle[idx] * 180) / Math.PI;
      if (deg < 0) deg += 180;

      let q = 255, r = 255;
      if ((deg >= 0 && deg < 22.5) || (deg >= 157.5 && deg <= 180)) {
        q = mag[idx + 1];
        r = mag[idx - 1];
      } else if (deg >= 22.5 && deg < 67.5) {
        q = mag[idx + w - 1];
        r = mag[idx - w + 1];
      } else if (deg >= 67.5 && deg < 112.5) {
        q = mag[idx + w];
        r = mag[idx - w];
      } else {
        q = mag[idx - w - 1];
        r = mag[idx + w + 1];
      }

      if (m >= q && m >= r) {
        nms[idx] = m;
      }
    }
  }

  // 3. Double Threshold & Hysteresis Edge Tracking
  const low = Math.min(lowThresh, highThresh - 5);
  const high = Math.max(highThresh, low + 5);
  const state = new Uint8Array(w * h); // 0=none, 1=weak, 2=strong
  const stack: number[] = [];

  for (let i = 0; i < w * h; i++) {
    if (nms[i] >= high) {
      state[i] = 2;
      stack.push(i);
    } else if (nms[i] >= low) {
      state[i] = 1;
    }
  }

  while (stack.length > 0) {
    const idx = stack.pop()!;
    const x = idx % w;
    const y = Math.floor(idx / w);
    for (let dy = -1; dy <= 1; dy++) {
      for (let dx = -1; dx <= 1; dx++) {
        if (dx === 0 && dy === 0) continue;
        const nx = x + dx;
        const ny = y + dy;
        if (nx >= 0 && nx < w && ny >= 0 && ny < h) {
          const nIdx = ny * w + nx;
          if (state[nIdx] === 1) {
            state[nIdx] = 2;
            stack.push(nIdx);
          }
        }
      }
    }
  }

  const out = new Uint8ClampedArray(w * h * 4);
  for (let j = 0, i = 0; j < w * h; j++, i += 4) {
    const v = state[j] === 2 ? 255 : 0;
    out[i] = v;
    out[i + 1] = v;
    out[i + 2] = v;
    out[i + 3] = data[i + 3];
  }
  return new ImageData(out, w, h);
}

// ============================================================================
// Color Lookup for Intensity Distribution (MATLAB jet colormap)
// ============================================================================

function jetColorMap(v: number): [number, number, number] {
  const x = v / 255;
  const r = clampByte(255 * Math.min(Math.max(1.5 - Math.abs(4 * x - 3), 0), 1));
  const g = clampByte(255 * Math.min(Math.max(1.5 - Math.abs(4 * x - 2), 0), 1));
  const b = clampByte(255 * Math.min(Math.max(1.5 - Math.abs(4 * x - 1), 0), 1));
  return [r, g, b];
}

// ============================================================================
// Master Processor Entrypoint
// ============================================================================

export function processMatlabDip(
  originalImage: ImageData,
  technique: DipTechniqueId,
  params: DipParams
): DipResult {
  // Never mutate originalImage; optionally inject simulated test noise only when explicitly selected in Noise Observation
  const activeInput =
    technique === 'noise_observation' && params.noiseTestInjection !== 'none'
      ? injectTestNoise(originalImage, params.noiseTestInjection, params.noiseDensity)
      : originalImage;

  const { width: w, height: h, data } = activeInput;
  const origHist = computeHistogram(activeInput);
  const origStats = computeImageStats(activeInput, origHist);

  let processed: ImageData;
  let matlabCommand = '';
  let notes = '';
  let computedThreshold: number | undefined;

  switch (technique) {
    // ------------------------------------------------------------------------
    // MODULE 1: IMAGE ENHANCEMENT (12 TECHNIQUES)
    // ------------------------------------------------------------------------
    case 'negative': {
      const out = new Uint8ClampedArray(data.length);
      for (let i = 0; i < data.length; i += 4) {
        out[i] = 255 - data[i];
        out[i + 1] = 255 - data[i + 1];
        out[i + 2] = 255 - data[i + 2];
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand = 'I_out = imcomplement(I);';
      notes = 'Inverted every pixel via s = 255 - r, enhancing light-on-dark structures.';
      break;
    }

    case 'log': {
      const gain = params.logGain;
      const scale = (255 / Math.log(1 + 255)) * gain;
      const lut = new Uint8ClampedArray(256);
      for (let r = 0; r < 256; r++) {
        lut[r] = clampByte(scale * Math.log(1 + r));
      }
      const out = new Uint8ClampedArray(data.length);
      for (let i = 0; i < data.length; i += 4) {
        out[i] = lut[data[i]];
        out[i + 1] = lut[data[i + 1]];
        out[i + 2] = lut[data[i + 2]];
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand = `c = ${gain.toFixed(2)}; I_out = im2uint8(mat2gray(c * log(1 + im2double(I))));`;
      notes = `Log dynamic range compression applied with gain c = ${gain.toFixed(2)}.`;
      break;
    }

    case 'gamma': {
      const gamma = Math.max(0.1, params.gamma);
      const lut = new Uint8ClampedArray(256);
      for (let r = 0; r < 256; r++) {
        lut[r] = clampByte(255 * Math.pow(r / 255, gamma));
      }
      const out = new Uint8ClampedArray(data.length);
      for (let i = 0; i < data.length; i += 4) {
        out[i] = lut[data[i]];
        out[i + 1] = lut[data[i + 1]];
        out[i + 2] = lut[data[i + 2]];
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand = `I_out = imadjust(I, [], [], ${gamma.toFixed(2)});`;
      notes = `Power-law transformation with γ = ${gamma.toFixed(2)} (${gamma < 1 ? 'shadow lift' : gamma > 1 ? 'midtone/shadow deepening' : 'identity'}).`;
      break;
    }

    case 'histeq': {
      // Equalize luminance CDF while preserving RGB color ratios (MATLAB HSV/YCbCr V-equalization pattern)
      const total = w * h;
      const cdf = new Uint32Array(256);
      let running = 0;
      let cdfMin = -1;
      for (let b = 0; b < 256; b++) {
        running += origHist.luminance[b];
        cdf[b] = running;
        if (cdfMin === -1 && running > 0) cdfMin = running;
      }
      const denom = Math.max(1, total - Math.max(0, cdfMin));
      const lut = new Uint8ClampedArray(256);
      for (let b = 0; b < 256; b++) {
        lut[b] = clampByte(((cdf[b] - Math.max(0, cdfMin)) / denom) * 255);
      }

      const out = new Uint8ClampedArray(data.length);
      for (let i = 0; i < data.length; i += 4) {
        const r = data[i];
        const g = data[i + 1];
        const b = data[i + 2];
        const y = Math.min(255, Math.round(0.2989 * r + 0.5870 * g + 0.1140 * b));
        const targetY = lut[y];
        if (origStats.isGrayscale || y === 0) {
          out[i] = targetY;
          out[i + 1] = targetY;
          out[i + 2] = targetY;
        } else {
          const ratio = targetY / y;
          out[i] = clampByte(r * ratio);
          out[i + 1] = clampByte(g * ratio);
          out[i + 2] = clampByte(b * ratio);
        }
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand = origStats.isGrayscale
        ? 'I_out = histeq(I);'
        : 'HSV = rgb2hsv(I); HSV(:,:,3) = histeq(HSV(:,:,3)); I_out = hsv2rgb(HSV);';
      notes = `Global CDF histogram equalization complete (Entropy: ${origStats.entropy} → recalculated).`;
      break;
    }

    case 'contrast_stretch': {
      const total = w * h;
      const lowTarget = (params.contrastLowPct / 100) * total;
      const highTarget = (params.contrastHighPct / 100) * total;

      let cum = 0;
      let rLow = 0;
      let rHigh = 255;
      for (let b = 0; b < 256; b++) {
        cum += origHist.luminance[b];
        if (cum >= lowTarget && rLow === 0) rLow = b;
        if (cum >= highTarget) {
          rHigh = b;
          break;
        }
      }
      if (rHigh <= rLow) rHigh = Math.min(255, rLow + 1);

      const lut = new Uint8ClampedArray(256);
      const span = rHigh - rLow;
      for (let r = 0; r < 256; r++) {
        lut[r] = clampByte(((r - rLow) / span) * 255);
      }

      const out = new Uint8ClampedArray(data.length);
      for (let i = 0; i < data.length; i += 4) {
        out[i] = lut[data[i]];
        out[i + 1] = lut[data[i + 1]];
        out[i + 2] = lut[data[i + 2]];
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand = `I_out = imadjust(I, [${(rLow / 255).toFixed(2)} ${(rHigh / 255).toFixed(2)}], [0 1]);`;
      notes = `Stretched intensity window [${rLow}, ${rHigh}] (${params.contrastLowPct}%–${params.contrastHighPct}%) to full [0, 255].`;
      break;
    }

    case 'smoothing': {
      processed = boxFilterRGB(activeInput, params.kernelSize);
      matlabCommand = `h = fspecial('average', ${params.kernelSize}); I_out = imfilter(I, h, 'replicate');`;
      notes = `Spatial averaging smoothing (${params.kernelSize}×${params.kernelSize} kernel) preserving image dimensions.`;
      break;
    }

    case 'mean_filter': {
      processed = boxFilterRGB(activeInput, params.kernelSize);
      matlabCommand = `K = ones(${params.kernelSize}) / ${params.kernelSize * params.kernelSize}; I_out = imfilter(I, K, 'replicate');`;
      notes = `Uniform ${params.kernelSize}×${params.kernelSize} Mean Filter applied across all channels.`;
      break;
    }

    case 'median_filter': {
      processed = medianFilterRGB(activeInput, params.kernelSize);
      matlabCommand = origStats.isGrayscale
        ? `I_out = medfilt2(I, [${params.kernelSize} ${params.kernelSize}]);`
        : `I_out = cat(3, medfilt2(I(:,:,1), [${params.kernelSize} ${params.kernelSize}]), medfilt2(I(:,:,2), [${params.kernelSize} ${params.kernelSize}]), medfilt2(I(:,:,3), [${params.kernelSize} ${params.kernelSize}]));`;
      notes = `Non-linear ${params.kernelSize}×${params.kernelSize} Median Filter eliminates impulse noise while keeping crisp edges.`;
      break;
    }

    case 'gaussian_filter': {
      processed = gaussianFilterRGB(activeInput, params.kernelSize, params.gaussianSigma);
      matlabCommand = `I_out = imgaussfilt(I, ${params.gaussianSigma.toFixed(2)}, 'FilterSize', ${params.kernelSize});`;
      notes = `2D Separable Gaussian convolution (${params.kernelSize}×${params.kernelSize}, σ = ${params.gaussianSigma.toFixed(2)}).`;
      break;
    }

    case 'sharpening': {
      const blurred = gaussianFilterRGB(activeInput, 5, Math.max(0.8, params.gaussianSigma));
      const alpha = params.sharpenAmount;
      const out = new Uint8ClampedArray(data.length);
      for (let i = 0; i < data.length; i += 4) {
        out[i] = clampByte(data[i] + alpha * (data[i] - blurred.data[i]));
        out[i + 1] = clampByte(data[i + 1] + alpha * (data[i + 1] - blurred.data[i + 1]));
        out[i + 2] = clampByte(data[i + 2] + alpha * (data[i + 2] - blurred.data[i + 2]));
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand = `I_out = imsharpen(I, 'Radius', ${params.gaussianSigma.toFixed(1)}, 'Amount', ${alpha.toFixed(2)});`;
      notes = `Unsharp mask sharpening applied with Amount α = ${alpha.toFixed(2)}.`;
      break;
    }

    case 'laplacian_filter': {
      const out = new Uint8ClampedArray(data.length);
      const isSharpen = params.laplacianMode === 'sharpen';

      for (let y = 0; y < h; y++) {
        for (let x = 0; x < w; x++) {
          const cIdx = (y * w + x) * 4;
          const up = getPixelIdx(x, y - 1, w, h);
          const dn = getPixelIdx(x, y + 1, w, h);
          const lf = getPixelIdx(x - 1, y, w, h);
          const rt = getPixelIdx(x + 1, y, w, h);

          for (let ch = 0; ch < 3; ch++) {
            const lap = data[up + ch] + data[dn + ch] + data[lf + ch] + data[rt + ch] - 4 * data[cIdx + ch];
            if (isSharpen) {
              // Sharpened composite: f - ∇²f (since center weight in standard Laplacian is -4)
              out[cIdx + ch] = clampByte(data[cIdx + ch] - lap);
            } else {
              // Scaled magnitude edge response for visualization
              out[cIdx + ch] = clampByte(Math.abs(lap) * 2.2);
            }
          }
          out[cIdx + 3] = data[cIdx + 3];
        }
      }
      processed = new ImageData(out, w, h);
      matlabCommand = isSharpen
        ? "h = fspecial('laplacian', 0); I_out = I - imfilter(I, h, 'replicate');"
        : "h = fspecial('laplacian', 0); I_out = abs(imfilter(im2double(I), h, 'replicate'));";
      notes = isSharpen
        ? 'Laplacian composite enhancement (I - ∇²I) boosting second-derivative edge transitions.'
        : 'Raw 4-neighbor Laplacian second-derivative magnitude response.';
      break;
    }

    case 'high_pass_filter': {
      const lowPass = gaussianFilterRGB(activeInput, params.kernelSize, Math.max(1.2, params.gaussianSigma * 1.5));
      const boost = params.highPassBoost;
      const out = new Uint8ClampedArray(data.length);
      for (let i = 0; i < data.length; i += 4) {
        const hpR = data[i] - lowPass.data[i];
        const hpG = data[i + 1] - lowPass.data[i + 1];
        const hpB = data[i + 2] - lowPass.data[i + 2];
        // High-boost output preserves spatial context while amplifying high frequencies
        out[i] = clampByte(data[i] + boost * hpR);
        out[i + 1] = clampByte(data[i + 1] + boost * hpG);
        out[i + 2] = clampByte(data[i + 2] + boost * hpB);
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand = `I_lp = imgaussfilt(I, ${(params.gaussianSigma * 1.5).toFixed(2)}); I_out = I + ${boost.toFixed(2)} * (I - I_lp);`;
      notes = `Spatial High-Pass / High-Boost filter (boost = ${boost.toFixed(2)}) isolating & amplifying fine structure.`;
      break;
    }

    // ------------------------------------------------------------------------
    // MODULE 2: IMAGE OBSERVATION & ANALYSIS (11 TECHNIQUES)
    // ------------------------------------------------------------------------
    case 'original': {
      processed = cloneImageData(activeInput);
      matlabCommand = 'figure; imshow(I); title("Original Input Image");';
      notes = 'Identity display of original unmodified image.';
      break;
    }

    case 'grayscale': {
      const gray = toGrayArray(activeInput);
      processed = grayToImageData(gray, w, h, data);
      matlabCommand = 'I_gray = rgb2gray(I); imshow(I_gray);';
      notes = 'Converted to luminance plane using ITU-R BT.601 weights (0.2989R + 0.5870G + 0.1140B).';
      break;
    }

    case 'rgb_channels': {
      const out = new Uint8ClampedArray(data.length);
      if (params.rgbChannel === 'all_split') {
        // 2x2 Quadrant Montage: TL = Original, TR = Red, BL = Green, BR = Blue
        const halfW = Math.floor(w / 2);
        const halfH = Math.floor(h / 2);
        for (let y = 0; y < h; y++) {
          for (let x = 0; x < w; x++) {
            const qx = x >= halfW ? x - halfW : x;
            const qy = y >= halfH ? y - halfH : y;
            const sx = Math.min(w - 1, Math.floor((qx / Math.max(1, halfW)) * w));
            const sy = Math.min(h - 1, Math.floor((qy / Math.max(1, halfH)) * h));
            const sIdx = (sy * w + sx) * 4;
            const dIdx = (y * w + x) * 4;

            // Thin 1px divider line
            if (Math.abs(x - halfW) <= 1 || Math.abs(y - halfH) <= 1) {
              out[dIdx] = 30;
              out[dIdx + 1] = 41;
              out[dIdx + 2] = 59;
              out[dIdx + 3] = 255;
              continue;
            }

            if (x < halfW && y < halfH) {
              // Original RGB
              out[dIdx] = data[sIdx];
              out[dIdx + 1] = data[sIdx + 1];
              out[dIdx + 2] = data[sIdx + 2];
            } else if (x >= halfW && y < halfH) {
              // Red Plane
              out[dIdx] = data[sIdx];
              out[dIdx + 1] = params.rgbTinted ? 0 : data[sIdx];
              out[dIdx + 2] = params.rgbTinted ? 0 : data[sIdx];
            } else if (x < halfW && y >= halfH) {
              // Green Plane
              out[dIdx] = params.rgbTinted ? 0 : data[sIdx + 1];
              out[dIdx + 1] = data[sIdx + 1];
              out[dIdx + 2] = params.rgbTinted ? 0 : data[sIdx + 1];
            } else {
              // Blue Plane
              out[dIdx] = params.rgbTinted ? 0 : data[sIdx + 2];
              out[dIdx + 1] = params.rgbTinted ? 0 : data[sIdx + 2];
              out[dIdx + 2] = data[sIdx + 2];
            }
            out[dIdx + 3] = 255;
          }
        }
        matlabCommand = 'montage({I, I(:,:,1), I(:,:,2), I(:,:,3)}, "Size", [2 2]);';
        notes = '2×2 MATLAB Quadrant Montage: [Top-Left: RGB, Top-Right: Red, Bottom-Left: Green, Bottom-Right: Blue].';
      } else {
        const chOffset = params.rgbChannel === 'red' ? 0 : params.rgbChannel === 'green' ? 1 : 2;
        for (let i = 0; i < data.length; i += 4) {
          const val = data[i + chOffset];
          if (params.rgbTinted) {
            out[i] = params.rgbChannel === 'red' ? val : 0;
            out[i + 1] = params.rgbChannel === 'green' ? val : 0;
            out[i + 2] = params.rgbChannel === 'blue' ? val : 0;
          } else {
            out[i] = out[i + 1] = out[i + 2] = val;
          }
          out[i + 3] = data[i + 3];
        }
        const chNum = chOffset + 1;
        matlabCommand = `I_${params.rgbChannel[0].toUpperCase()} = I(:,:,${chNum}); imshow(I_${params.rgbChannel[0].toUpperCase()});`;
        notes = `Isolated ${params.rgbChannel.toUpperCase()} channel (${params.rgbTinted ? 'spectral tint' : 'grayscale intensity'}).`;
      }
      processed = new ImageData(out, w, h);
      break;
    }

    case 'histogram_analysis': {
      // Display luminance plane alongside live imhist analysis charts
      const gray = toGrayArray(activeInput);
      processed = grayToImageData(gray, w, h, data);
      matlabCommand = 'figure; subplot(1,2,1); imshow(I); subplot(1,2,2); imhist(rgb2gray(I));';
      notes = `Histogram analysis complete: Mean=${origStats.mean}, Median=${origStats.median}, Entropy=${origStats.entropy} bits/px.`;
      break;
    }

    case 'intensity_distribution': {
      const gray = toGrayArray(activeInput);
      const out = new Uint8ClampedArray(w * h * 4);
      for (let j = 0, i = 0; j < gray.length; j++, i += 4) {
        const [r, g, b] = jetColorMap(gray[j]);
        out[i] = r;
        out[i + 1] = g;
        out[i + 2] = b;
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand = 'imagesc(rgb2gray(I)); colormap(jet); colorbar;';
      notes = 'Mapped pixel intensity [0..255] onto MATLAB Jet false-color heat spectrum (Blue=Dark, Green=Mid, Red=Bright).';
      break;
    }

    case 'sobel_edge': {
      processed = directionalEdge(activeInput, 'sobel', params.edgeThreshold);
      matlabCommand = `BW = edge(rgb2gray(I), 'sobel', ${(params.edgeThreshold / 255).toFixed(2)}); imshow(BW);`;
      notes = `Sobel gradient edge detection (${params.edgeThreshold > 0 ? `threshold T = ${params.edgeThreshold}` : 'continuous magnitude'}).`;
      break;
    }

    case 'prewitt_edge': {
      processed = directionalEdge(activeInput, 'prewitt', params.edgeThreshold);
      matlabCommand = `BW = edge(rgb2gray(I), 'prewitt', ${(params.edgeThreshold / 255).toFixed(2)}); imshow(BW);`;
      notes = `Prewitt 3×3 gradient edge detection (${params.edgeThreshold > 0 ? `threshold T = ${params.edgeThreshold}` : 'continuous magnitude'}).`;
      break;
    }

    case 'canny_edge': {
      processed = cannyEdge(activeInput, params.cannyLow, params.cannyHigh, params.gaussianSigma);
      matlabCommand = `BW = edge(rgb2gray(I), 'canny', [${(params.cannyLow / 255).toFixed(2)} ${(params.cannyHigh / 255).toFixed(2)}], ${params.gaussianSigma.toFixed(2)});`;
      notes = `4-stage Canny detector (σ=${params.gaussianSigma.toFixed(1)}, Low=${params.cannyLow}, High=${params.cannyHigh}) with hysteresis thinning.`;
      break;
    }

    case 'thresholding': {
      const thresh = params.thresholdMode === 'otsu' ? origStats.otsuThreshold : params.manualThreshold;
      computedThreshold = thresh;
      const gray = toGrayArray(activeInput);
      const out = new Uint8ClampedArray(w * h * 4);
      for (let j = 0, i = 0; j < gray.length; j++, i += 4) {
        const isFg = gray[j] >= thresh;
        const v = (params.binaryInvert ? !isFg : isFg) ? 255 : 0;
        out[i] = out[i + 1] = out[i + 2] = v;
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand =
        params.thresholdMode === 'otsu'
          ? `T = graythresh(I); % Otsu = ${thresh}/255\nBW = imbinarize(rgb2gray(I), T);`
          : `T = ${thresh}/255;\nBW = imbinarize(rgb2gray(I), T);`;
      notes = `${params.thresholdMode === 'otsu' ? "Automatic Otsu's" : 'Manual'} threshold applied at T = ${thresh} (${(thresh / 255).toFixed(3)} normalized).`;
      break;
    }

    case 'binary': {
      const thresh = params.thresholdMode === 'otsu' ? origStats.otsuThreshold : params.manualThreshold;
      computedThreshold = thresh;
      const gray = toGrayArray(activeInput);
      const out = new Uint8ClampedArray(w * h * 4);
      let fgCount = 0;
      for (let j = 0, i = 0; j < gray.length; j++, i += 4) {
        const isFg = gray[j] >= thresh;
        const bit = params.binaryInvert ? !isFg : isFg;
        if (bit) fgCount++;
        const v = bit ? 255 : 0;
        out[i] = out[i + 1] = out[i + 2] = v;
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      const fgPct = ((fgCount / Math.max(1, w * h)) * 100).toFixed(1);
      matlabCommand = `BW = imbinarize(rgb2gray(I), ${(thresh / 255).toFixed(3)});`;
      notes = `Binary logical conversion: ${fgPct}% foreground pixels (T = ${thresh}${params.binaryInvert ? ', inverted' : ''}).`;
      break;
    }

    case 'noise_observation': {
      const denoised = medianFilterRGB(activeInput, 3);
      const out = new Uint8ClampedArray(w * h * 4);
      for (let i = 0; i < data.length; i += 4) {
        const dr = Math.abs(data[i] - denoised.data[i]);
        const dg = Math.abs(data[i + 1] - denoised.data[i + 1]);
        const db = Math.abs(data[i + 2] - denoised.data[i + 2]);
        const diff = Math.max(dr, dg, db);

        if (params.noiseViewMode === 'residual') {
          // Amplified spatial noise residual map
          const amp = clampByte(diff * 4);
          out[i] = amp;
          out[i + 1] = clampByte(diff * 2.5);
          out[i + 2] = clampByte(amp * 1.1);
        } else {
          // Overlay anomalies in bright magenta/cyan over dimmed background
          if (diff > 18) {
            out[i] = 244;
            out[i + 1] = 63;
            out[i + 2] = 94;
          } else {
            out[i] = Math.round(data[i] * 0.45);
            out[i + 1] = Math.round(data[i + 1] * 0.45);
            out[i + 2] = Math.round(data[i + 2] * 0.45);
          }
        }
        out[i + 3] = data[i + 3];
      }
      processed = new ImageData(out, w, h);
      matlabCommand =
        params.noiseTestInjection === 'none'
          ? 'residual = imabsdiff(I, medfilt2(rgb2gray(I))); imshow(residual * 4);'
          : `I_noisy = imnoise(I, '${params.noiseTestInjection === 'salt_pepper' ? 'salt & pepper' : 'gaussian'}', ${params.noiseDensity}); residual = imabsdiff(I_noisy, medfilt2(I_noisy));`;
      notes = `Estimated Noise σ̂ = ${origStats.estimatedNoiseSigma} | Impulse spikes: ${origStats.impulseNoisePct}%.`;
      break;
    }
  }

  const procHist = computeHistogram(processed);
  const procStats = computeImageStats(processed, procHist);
  const comparison = computeComparisonMetrics(activeInput, processed);

  return {
    processed,
    matlabCommand,
    notes,
    computedThreshold,
    origStats,
    procStats,
    origHistogram: origHist,
    procHistogram: procHist,
    comparison,
    activeInputImage: activeInput,
  };
}

/**
 * Computes pixel-wise absolute difference image (imabsdiff(I, I_out)) for visual inspection
 */
export function computeDifferenceImage(a: ImageData, b: ImageData): ImageData {
  const w = Math.min(a.width, b.width);
  const h = Math.min(a.height, b.height);
  const out = new Uint8ClampedArray(w * h * 4);
  for (let i = 0; i < out.length; i += 4) {
    out[i] = clampByte(Math.abs(a.data[i] - b.data[i]) * 2);
    out[i + 1] = clampByte(Math.abs(a.data[i + 1] - b.data[i + 1]) * 2);
    out[i + 2] = clampByte(Math.abs(a.data[i + 2] - b.data[i + 2]) * 2);
    out[i + 3] = 255;
  }
  return new ImageData(out, w, h);
}

// ============================================================================
// Built-in Sample Image Generator (works offline without needing external files)
// ============================================================================

export type SamplePresetId = 'wildlife_twilight' | 'edge_calibration' | 'noisy_thermal';

export function generateSampleImageData(preset: SamplePresetId, width = 640, height = 400): ImageData {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d')!;

  if (preset === 'wildlife_twilight') {
    // Low-light savanna twilight scene with moonlit silhouette (great for Gamma, Log, HistEq, Contrast Stretch)
    const sky = ctx.createLinearGradient(0, 0, 0, height * 0.72);
    sky.addColorStop(0, '#070b18');
    sky.addColorStop(0.55, '#132038');
    sky.addColorStop(1, '#1d3145');
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, width, height);

    // Subtle moon glow
    const moon = ctx.createRadialGradient(width * 0.76, height * 0.24, 6, width * 0.76, height * 0.24, 85);
    moon.addColorStop(0, 'rgba(205, 225, 245, 0.75)');
    moon.addColorStop(0.25, 'rgba(130, 165, 200, 0.25)');
    moon.addColorStop(1, 'rgba(20, 35, 55, 0)');
    ctx.fillStyle = moon;
    ctx.fillRect(0, 0, width, height);

    // Distant ridge
    ctx.fillStyle = '#0e1924';
    ctx.beginPath();
    ctx.moveTo(0, height * 0.68);
    ctx.lineTo(width * 0.25, height * 0.56);
    ctx.lineTo(width * 0.55, height * 0.64);
    ctx.lineTo(width * 0.85, height * 0.54);
    ctx.lineTo(width, height * 0.62);
    ctx.lineTo(width, height);
    ctx.lineTo(0, height);
    ctx.closePath();
    ctx.fill();

    // Foreground ground + foliage textures
    ctx.fillStyle = '#0a1418';
    ctx.fillRect(0, height * 0.68, width, height * 0.32);

    // Acacia tree silhouette
    ctx.strokeStyle = '#182b33';
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.moveTo(width * 0.2, height * 0.72);
    ctx.lineTo(width * 0.21, height * 0.44);
    ctx.stroke();
    ctx.fillStyle = '#15272e';
    ctx.beginPath();
    ctx.ellipse(width * 0.21, height * 0.42, 75, 18, 0, 0, Math.PI * 2);
    ctx.fill();

    // Wildlife silhouette (stag / antelope in low-light shadow)
    ctx.fillStyle = '#1f3640';
    ctx.beginPath();
    ctx.ellipse(width * 0.54, height * 0.65, 42, 22, -0.08, 0, Math.PI * 2);
    ctx.fill();
    // Legs
    ctx.lineWidth = 5;
    ctx.strokeStyle = '#1d333c';
    for (const lx of [-24, -14, 16, 26]) {
      ctx.beginPath();
      ctx.moveTo(width * 0.54 + lx, height * 0.68);
      ctx.lineTo(width * 0.54 + lx + (lx > 0 ? 3 : -3), height * 0.78);
      ctx.stroke();
    }
    // Neck & head + antlers
    ctx.beginPath();
    ctx.moveTo(width * 0.54 + 28, height * 0.62);
    ctx.lineTo(width * 0.54 + 44, height * 0.50);
    ctx.lineTo(width * 0.54 + 58, height * 0.52);
    ctx.stroke();
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(width * 0.54 + 44, height * 0.50);
    ctx.lineTo(width * 0.54 + 38, height * 0.42);
    ctx.moveTo(width * 0.54 + 41, height * 0.46);
    ctx.lineTo(width * 0.54 + 49, height * 0.43);
    ctx.stroke();

    // Subtle canopy detail lines so sharpening/edges reveal structure
    ctx.fillStyle = 'rgba(70, 110, 120, 0.22)';
    for (let i = 0; i < 45; i++) {
      const gx = (i * 19) % width;
      const gy = height * 0.72 + ((i * 23) % (height * 0.24));
      ctx.fillRect(gx, gy, 3, 12);
    }
  } else if (preset === 'edge_calibration') {
    // High-precision DIP Calibration & Edge Test Pattern (Cameraman/Geometry style)
    ctx.fillStyle = '#181c24';
    ctx.fillRect(0, 0, width, height);

    // Grayscale ramp at bottom
    const rampGrad = ctx.createLinearGradient(20, 0, width - 20, 0);
    rampGrad.addColorStop(0, '#000000');
    rampGrad.addColorStop(1, '#ffffff');
    ctx.fillStyle = rampGrad;
    ctx.fillRect(20, height - 55, width - 40, 32);

    // RGB Primary color patches
    ctx.fillStyle = '#ef4444';
    ctx.fillRect(35, 30, 85, 70);
    ctx.fillStyle = '#10b981';
    ctx.fillRect(135, 30, 85, 70);
    ctx.fillStyle = '#3b82f6';
    ctx.fillRect(235, 30, 85, 70);

    // Concentric rings (great for Sobel / Prewitt / Canny / Laplacian)
    for (let r = 110; r >= 20; r -= 22) {
      ctx.strokeStyle = r % 44 === 0 ? '#e2e8f0' : '#64748b';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(width * 0.72, height * 0.44, r, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Checkerboard grid block
    const sq = 22;
    for (let ry = 0; ry < 5; ry++) {
      for (let rx = 0; rx < 6; rx++) {
        ctx.fillStyle = (rx + ry) % 2 === 0 ? '#f8fafc' : '#0f172a';
        ctx.fillRect(45 + rx * sq, 140 + ry * sq, sq, sq);
      }
    }

    // Diagonal star burst lines
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 2.5;
    for (let a = 0; a < Math.PI; a += Math.PI / 6) {
      ctx.beginPath();
      ctx.moveTo(width * 0.42 - Math.cos(a) * 55, height * 0.52 - Math.sin(a) * 55);
      ctx.lineTo(width * 0.42 + Math.cos(a) * 55, height * 0.52 + Math.sin(a) * 55);
      ctx.stroke();
    }
  } else {
    // Noisy thermal / drone frame (ideal for Median / Gaussian / Thresholding / Noise Detection)
    const grad = ctx.createRadialGradient(width * 0.5, height * 0.5, 20, width * 0.5, height * 0.5, width * 0.55);
    grad.addColorStop(0, '#3a4a5e');
    grad.addColorStop(1, '#101826');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, width, height);

    // Bright thermal wildlife signature shapes
    ctx.fillStyle = '#e8edf5';
    ctx.beginPath();
    ctx.ellipse(width * 0.36, height * 0.48, 52, 28, 0.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.arc(width * 0.45, height * 0.42, 18, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#cbd5e1';
    ctx.beginPath();
    ctx.ellipse(width * 0.68, height * 0.62, 34, 20, -0.15, 0, Math.PI * 2);
    ctx.fill();

    const raw = ctx.getImageData(0, 0, width, height);
    return injectTestNoise(raw, 'salt_pepper', 0.06);
  }

  return ctx.getImageData(0, 0, width, height);
}
