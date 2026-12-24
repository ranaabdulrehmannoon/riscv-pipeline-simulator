import { cva, type VariantProps } from 'class-variance-authority';
import type { ComponentProps } from 'react';

import { cn } from '@/lib/utils';

export const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-xs leading-none font-medium tracking-wide whitespace-nowrap uppercase',
  {
    variants: {
      tone: {
        neutral: 'bg-background text-muted ring-1 ring-border-strong',
        info: 'bg-primary/10 text-primary ring-1 ring-primary/30',
        blue: 'bg-accent-blue/10 text-accent-blue ring-1 ring-accent-blue/30',
        branch: 'bg-accent-violet/10 text-accent-violet ring-1 ring-accent-violet/30',
        success: 'bg-success/10 text-success ring-1 ring-success/30',
        warning: 'bg-warning/10 text-warning ring-1 ring-warning/30',
        danger: 'bg-danger/10 text-danger ring-1 ring-danger/30',
      },
    },
    defaultVariants: { tone: 'neutral' },
  },
);

export type BadgeTone = NonNullable<VariantProps<typeof badgeVariants>['tone']>;

export function Badge({
  className,
  tone,
  ...props
}: ComponentProps<'span'> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
