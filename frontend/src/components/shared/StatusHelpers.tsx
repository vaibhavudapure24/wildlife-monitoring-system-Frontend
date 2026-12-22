import { AlertTriangle, HelpCircle, Cpu } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent } from '@/components/ui/card';

export function SimulatedBadge({
  isSimulated,
  label = 'SIMULATED DATA',
}: {
  isSimulated?: boolean;
  label?: string;
}) {
  if (!isSimulated) return null;
  return (
    <Badge variant="simulated" title="ESP32-S3 hardware not connected; showing BMS simulator stream">
      <Cpu className="h-3 w-3" />
      {label}
    </Badge>
  );
}

export function NotAvailableState({
  title = 'Not available yet',
  description = 'This module is planned or no live API records are available yet.',
}: {
  title?: string;
  description?: string;
}) {
  return (
    <Card className="border-dashed">
      <CardContent className="flex flex-col items-center justify-center py-8 text-center">
        <HelpCircle className="h-8 w-8 text-muted-foreground mb-2" />
        <div className="text-sm font-semibold">{title}</div>
        <p className="text-xs text-muted-foreground max-w-md mt-1">{description}</p>
      </CardContent>
    </Card>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <Card className="border-red-500/40 bg-red-500/5">
      <CardContent className="flex items-center justify-between gap-4 py-4">
        <div className="flex items-center gap-3">
          <AlertTriangle className="h-5 w-5 text-red-400 shrink-0" />
          <div>
            <div className="text-sm font-semibold text-red-400">Request failed</div>
            <div className="text-xs text-muted-foreground">{message}</div>
          </div>
        </div>
        {onRetry && (
          <button
            onClick={onRetry}
            className="px-3 py-1.5 rounded-lg border border-red-500/40 text-xs font-medium text-red-300 hover:bg-red-500/10"
          >
            Retry
          </button>
        )}
      </CardContent>
    </Card>
  );
}
