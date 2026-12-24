import type { ComponentProps, ReactNode } from 'react';

import { cn } from '@/lib/utils';

/** Bordered surface used for every dashboard panel. */
export function Panel({ className, ...props }: ComponentProps<'section'>) {
  return <section className={cn('card rounded-xl', className)} {...props} />;
}

export function PanelHeader({
  title,
  description,
  actions,
  className,
  id,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
  id?: string;
}) {
  return (
    <header
      className={cn(
        'border-border flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3',
        className,
      )}
    >
      <div className="min-w-0">
        <h2 id={id} className="text-foreground text-sm font-semibold tracking-tight">
          {title}
        </h2>
        {description ? <p className="text-muted mt-0.5 text-xs">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}
