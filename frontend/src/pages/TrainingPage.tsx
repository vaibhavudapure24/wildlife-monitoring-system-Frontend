import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Cpu, GraduationCap, Play, Upload } from 'lucide-react';
import { apiFetch, resolveAssetUrl } from '@/lib/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ErrorState, NotAvailableState } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';

interface TrainingStatusRes {
  active_model_type: string;
  active_model_path: string;
  available_weights: string[];
  training_status: string;
}

interface TrainingMetricsRes {
  has_metrics: boolean;
  message?: string;
  metrics: Record<string, unknown> | null;
  confusion_matrix_url: string | null;
}

interface TrainingDatasetsRes {
  datasets: Array<{ data_yaml: string; names?: string[]; nc?: number; splits?: Record<string, number> }>;
  sample_images_count: number;
  behavior_model: { type: string; is_trained: boolean; mode: string };
  anomaly_models: {
    method: string;
    isolation_forest_loaded: boolean;
    one_class_svm_loaded: boolean;
    autoencoder_loaded: boolean;
  };
}

export function TrainingPage() {
  const { apiUrl, pushToast } = useAppStore();
  const [dataYaml, setDataYaml] = useState('datasets/wildlife_dataset/data.yaml');
  const [epochs, setEpochs] = useState(20);
  const [batch, setBatch] = useState(8);
  const [exportingOnnx, setExportingOnnx] = useState(false);

  const statusQuery = useQuery<TrainingStatusRes>({
    queryKey: ['training-status', apiUrl],
    queryFn: () => apiFetch('/training/status'),
    refetchInterval: 5000,
    retry: 1,
  });

  const metricsQuery = useQuery<TrainingMetricsRes>({
    queryKey: ['training-metrics', apiUrl],
    queryFn: () => apiFetch('/training/metrics'),
    retry: 1,
  });

  const datasetsQuery = useQuery<TrainingDatasetsRes>({
    queryKey: ['training-datasets', apiUrl],
    queryFn: () => apiFetch('/training/datasets'),
    retry: 1,
  });

  async function exportOnnx() {
    setExportingOnnx(true);
    try {
      const res = await apiFetch<{ onnx_path: string }>('/models/export-onnx', {
        method: 'POST',
        body: JSON.stringify({ imgsz: 640 }),
      });
      await statusQuery.refetch();
      pushToast({ title: 'Edge ONNX Model Exported', description: res.onnx_path, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'ONNX export failed', description: (e as Error).message, variant: 'destructive' });
    } finally {
      setExportingOnnx(false);
    }
  }

  async function switchModel(modelType: 'yolo11' | 'yolov8') {
    try {
      await apiFetch('/training/model', {
        method: 'POST',
        body: JSON.stringify({ model_type: modelType }),
      });
      await statusQuery.refetch();
      pushToast({ title: `Switched active model to ${modelType.toUpperCase()}`, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Model switch failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function uploadDataset(file?: File) {
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res = await apiFetch<{ path: string }>('/training/dataset', { method: 'POST', body: fd });
      pushToast({ title: 'Dataset uploaded', description: res.path, variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Upload failed', description: (e as Error).message, variant: 'destructive' });
    }
  }

  async function startTraining() {
    try {
      await apiFetch('/training/start', {
        method: 'POST',
        body: JSON.stringify({
          model_type: statusQuery.data?.active_model_type ?? 'yolo11',
          base_model: statusQuery.data?.active_model_path ?? 'models/yolo11n.pt',
          data_yaml: dataYaml,
          epochs,
          batch,
        }),
      });
      await statusQuery.refetch();
      pushToast({ title: 'YOLO training started', variant: 'success' });
    } catch (e) {
      pushToast({ title: 'Could not start training', description: (e as Error).message, variant: 'destructive' });
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <GraduationCap className="h-5 w-5 text-emerald-400" /> Model &amp; Training
          </h1>
          <p className="text-xs text-muted-foreground">
            Switch YOLO11 / YOLOv8, upload datasets, launch `training/train_yolo.py`, and inspect evaluation metrics
          </p>
        </div>
        <Badge variant="secondary">Job: {statusQuery.data?.training_status ?? 'idle'}</Badge>
      </div>

      {statusQuery.isError && <ErrorState message={(statusQuery.error as Error).message} onRetry={() => statusQuery.refetch()} />}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="glass-card">
          <CardHeader>
            <CardTitle>Active Detection Backbone</CardTitle>
            <CardDescription>
              Current: {statusQuery.data?.active_model_type?.toUpperCase()} ({statusQuery.data?.active_model_path})
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex gap-3">
              <Button
                variant={statusQuery.data?.active_model_type === 'yolo11' ? 'default' : 'outline'}
                onClick={() => switchModel('yolo11')}
                className="flex-1"
              >
                Use YOLO11
              </Button>
              <Button
                variant={statusQuery.data?.active_model_type === 'yolov8' ? 'default' : 'outline'}
                onClick={() => switchModel('yolov8')}
                className="flex-1"
              >
                Use YOLOv8
              </Button>
              <Button variant="outline" onClick={() => void exportOnnx()} disabled={exportingOnnx}>
                <Cpu className="h-3.5 w-3.5" /> {exportingOnnx ? 'Exporting...' : 'Export ONNX'}
              </Button>
            </div>

            <div>
              <div className="text-xs font-mono-tech text-muted-foreground mb-1.5">Available Local Weights:</div>
              <div className="flex flex-wrap gap-1.5">
                {(statusQuery.data?.available_weights ?? []).map((w) => (
                  <Badge key={w} variant="secondary">{w}</Badge>
                ))}
              </div>
            </div>

            {datasetsQuery.data && (
              <div className="rounded-lg border border-border/70 bg-background/50 p-3 text-xs space-y-1.5">
                <div className="font-semibold">AI Behavior &amp; Anomaly Models Status</div>
                <div className="flex flex-wrap gap-1.5">
                  <Badge variant={datasetsQuery.data.behavior_model.is_trained ? 'default' : 'warning'}>
                    Behavior ({datasetsQuery.data.behavior_model.type.toUpperCase()}): {datasetsQuery.data.behavior_model.mode}
                  </Badge>
                  <Badge variant={datasetsQuery.data.anomaly_models.isolation_forest_loaded ? 'default' : 'warning'}>
                    IsolationForest: {datasetsQuery.data.anomaly_models.isolation_forest_loaded ? 'loaded' : 'untrained'}
                  </Badge>
                  <Badge variant={datasetsQuery.data.anomaly_models.autoencoder_loaded ? 'default' : 'warning'}>
                    Autoencoder: {datasetsQuery.data.anomaly_models.autoencoder_loaded ? 'loaded' : 'untrained'}
                  </Badge>
                </div>
                <div className="text-[11px] text-muted-foreground">
                  Datasets detected: {datasetsQuery.data.datasets.length} YAML(s) | Sample images: {datasetsQuery.data.sample_images_count}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="glass-card">
          <CardHeader>
            <CardTitle>Dataset Upload &amp; Training Job</CardTitle>
            <CardDescription>Runs `python -m training.train_yolo`</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <label className="flex items-center justify-center gap-2 rounded-lg border border-dashed border-border p-3 cursor-pointer hover:border-emerald-500/50">
              <Upload className="h-4 w-4 text-emerald-400" />
              <span>Upload Dataset Archive (.zip / .yaml)</span>
              <input type="file" className="hidden" onChange={(e) => uploadDataset(e.target.files?.[0])} />
            </label>

            <div className="grid grid-cols-3 gap-2">
              <div className="col-span-3 sm:col-span-1">
                <label className="text-muted-foreground block mb-1">Epochs</label>
                <input type="number" value={epochs} onChange={(e) => setEpochs(Number(e.target.value))} className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
              </div>
              <div className="col-span-3 sm:col-span-1">
                <label className="text-muted-foreground block mb-1">Batch</label>
                <input type="number" value={batch} onChange={(e) => setBatch(Number(e.target.value))} className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5" />
              </div>
              <div className="col-span-3 sm:col-span-1 flex items-end">
                <Button onClick={startTraining} className="w-full" size="sm">
                  <Play className="h-3.5 w-3.5" /> Start
                </Button>
              </div>
            </div>

            <div>
              <label className="text-muted-foreground block mb-1">data.yaml path</label>
              <input value={dataYaml} onChange={(e) => setDataYaml(e.target.value)} className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono-tech" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Evaluation Metrics & Confusion Matrix */}
      <Card className="glass-card">
        <CardHeader>
          <CardTitle>Evaluation Metrics (mAP / Precision / Recall) &amp; Confusion Matrix</CardTitle>
          <CardDescription>Read directly from `outputs/evaluation/**/metrics.json`</CardDescription>
        </CardHeader>
        <CardContent>
          {!metricsQuery.data?.has_metrics ? (
            <NotAvailableState
              title="No evaluation runs yet"
              description={
                metricsQuery.data?.message ||
                'Run `python -m training.evaluate` after training to generate real mAP, precision, recall, and confusion matrix plots.'
              }
            />
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <pre className="rounded-xl bg-background/80 border border-border p-4 text-xs font-mono-tech overflow-x-auto">
                {JSON.stringify(metricsQuery.data.metrics, null, 2)}
              </pre>
              {metricsQuery.data.confusion_matrix_url && (
                <img
                  src={resolveAssetUrl(metricsQuery.data.confusion_matrix_url)}
                  alt="Confusion Matrix"
                  className="rounded-xl border border-border w-full object-contain bg-white"
                />
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
