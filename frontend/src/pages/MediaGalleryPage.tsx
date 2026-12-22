import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Image as ImageIcon, Film, FlaskConical, X } from 'lucide-react';
import { apiFetch, resolveAssetUrl } from '@/lib/api';
import { MediaItem } from '@/types/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState, NotAvailableState } from '@/components/shared/StatusHelpers';
import { useAppStore } from '@/store/useAppStore';

export function MediaGalleryPage() {
  const navigate = useNavigate();
  const apiUrl = useAppStore((s) => s.apiUrl);
  const [filter, setFilter] = useState<'all' | 'image' | 'video'>('all');
  const [preview, setPreview] = useState<MediaItem | null>(null);

  const query = useQuery<{ count: number; media: MediaItem[] }>({
    queryKey: ['media-gallery', apiUrl],
    queryFn: () => apiFetch('/media'),
    retry: 1,
  });

  const items = (query.data?.media ?? []).filter(
    (m) => filter === 'all' || m.media_type === filter
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold flex items-center gap-2">
            <ImageIcon className="h-5 w-5 text-emerald-400" /> Media Gallery
          </h1>
          <p className="text-xs text-muted-foreground">Snapshots and video clips captured or stored in datasets/outputs</p>
        </div>
        <div className="flex gap-1.5 text-xs">
          {(['all', 'image', 'video'] as const).map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`px-3 py-1.5 rounded-lg border capitalize ${
                filter === f ? 'border-emerald-500 bg-emerald-500/15 text-emerald-400' : 'border-border hover:bg-secondary'
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      {query.isError && <ErrorState message={(query.error as Error).message} onRetry={() => query.refetch()} />}

      {query.isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton className="h-48" /><Skeleton className="h-48" /><Skeleton className="h-48" /><Skeleton className="h-48" />
        </div>
      ) : items.length === 0 ? (
        <NotAvailableState title="No media clips or snapshots yet" description="Take a snapshot in Live Monitoring or upload media to populate the gallery." />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {items.map((item) => {
            const url = resolveAssetUrl(item.url);
            return (
              <Card
                key={item.id}
                className="glass-card overflow-hidden cursor-pointer hover:border-emerald-500/50 transition"
                onClick={() => setPreview(item)}
              >
                <div className="aspect-video bg-black flex items-center justify-center overflow-hidden">
                  {item.media_type === 'video' ? (
                    <div className="flex flex-col items-center text-muted-foreground text-xs">
                      <Film className="h-8 w-8 mb-1 text-emerald-400" />
                      <span>Video Clip</span>
                    </div>
                  ) : (
                    <img src={url} alt={item.filename} className="w-full h-full object-cover" />
                  )}
                </div>
                <CardHeader className="p-3">
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle className="text-xs truncate">{item.filename}</CardTitle>
                    <Badge variant="secondary">{item.media_type}</Badge>
                  </div>
                  <CardDescription className="truncate">{item.caption}</CardDescription>
                </CardHeader>
              </Card>
            );
          })}
        </div>
      )}

      {preview && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4" onClick={() => setPreview(null)}>
          <Card className="max-w-3xl w-full overflow-hidden" onClick={(e) => e.stopPropagation()}>
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <div>
                <CardTitle>{preview.filename}</CardTitle>
                <CardDescription>{preview.caption}</CardDescription>
              </div>
              <div className="flex items-center gap-2">
                {preview.media_type === 'image' && (
                  <button
                    onClick={() => {
                      const assetUrl = resolveAssetUrl(preview.url);
                      setPreview(null);
                      navigate(`/image-lab?imageUrl=${encodeURIComponent(assetUrl)}&name=${encodeURIComponent(preview.filename)}`);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3 py-1.5 text-xs font-medium transition"
                  >
                    <FlaskConical className="h-3.5 w-3.5" />
                    <span>Analyze in DIP Lab</span>
                  </button>
                )}
                <button onClick={() => setPreview(null)} aria-label="Close preview"><X className="h-5 w-5" /></button>
              </div>
            </CardHeader>
            <CardContent>
              {preview.media_type === 'video' ? (
                <video src={resolveAssetUrl(preview.url)} controls className="w-full max-h-[70vh] rounded-lg bg-black" />
              ) : (
                <img src={resolveAssetUrl(preview.url)} alt={preview.filename} className="w-full max-h-[70vh] object-contain rounded-lg bg-black" />
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
