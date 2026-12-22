import { useAppStore } from '@/store/useAppStore';
import { X, CheckCircle2, AlertTriangle, AlertOctagon, Info } from 'lucide-react';
import { AnimatePresence, motion } from 'framer-motion';
import { cn } from '@/lib/utils';

export function Toaster() {
  const { toasts, dismissToast } = useAppStore();

  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 w-80 max-w-[calc(100vw-2rem)] pointer-events-none">
      <AnimatePresence>
        {toasts.map((t) => {
          const Icon =
            t.variant === 'success'
              ? CheckCircle2
              : t.variant === 'warning'
              ? AlertTriangle
              : t.variant === 'destructive'
              ? AlertOctagon
              : Info;
          return (
            <motion.div
              key={t.id}
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 10, scale: 0.96 }}
              className={cn(
                'pointer-events-auto flex items-start gap-3 rounded-xl border p-3.5 shadow-xl backdrop-blur-md bg-card/95',
                t.variant === 'success' && 'border-emerald-500/40',
                t.variant === 'warning' && 'border-amber-500/40',
                t.variant === 'destructive' && 'border-red-500/40',
                (!t.variant || t.variant === 'default') && 'border-border'
              )}
            >
              <Icon
                className={cn(
                  'h-4 w-4 mt-0.5 shrink-0',
                  t.variant === 'success' && 'text-emerald-400',
                  t.variant === 'warning' && 'text-amber-400',
                  t.variant === 'destructive' && 'text-red-400',
                  (!t.variant || t.variant === 'default') && 'text-sky-400'
                )}
              />
              <div className="flex-1 min-w-0">
                <div className="text-xs font-semibold text-foreground">{t.title}</div>
                {t.description && (
                  <div className="text-[11px] text-muted-foreground mt-0.5 break-words">{t.description}</div>
                )}
              </div>
              <button
                onClick={() => dismissToast(t.id)}
                className="text-muted-foreground hover:text-foreground"
                aria-label="Dismiss toast"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
