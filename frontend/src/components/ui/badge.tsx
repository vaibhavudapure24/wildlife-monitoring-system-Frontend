import * as React from 'react';
import { cva, type VariantProps } from 'class-variance-authority';
import { cn } from '@/lib/utils';

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium font-mono-tech transition-colors',
  {
    variants: {
      variant: {
        default: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400',
        secondary: 'border-border bg-secondary text-secondary-foreground',
        warning: 'border-amber-500/40 bg-amber-500/15 text-amber-400',
        destructive: 'border-red-500/40 bg-red-500/15 text-red-400',
        outline: 'border-border text-foreground',
        simulated: 'border-amber-500/60 bg-amber-500/20 text-amber-300 uppercase tracking-wider',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
