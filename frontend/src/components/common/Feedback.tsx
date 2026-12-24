import { AlertTriangle, LoaderCircle, X } from 'lucide-react';
import type { ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

export function ErrorBanner({
  title = 'Request failed',
  message,
  onDismiss,
  action,
}: {
  title?: string;
  message: string;
  onDismiss?: () => void;
  action?: ReactNode;
}) {
  return (
    <div
      role="alert"
      className="border-danger/40 bg-danger/10 flex items-start gap-3 rounded-lg border px-4 py-3 text-sm"
    >
      <AlertTriangle className="text-danger mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="text-danger font-medium">{title}</p>
        <p className="text-foreground/90 mt-0.5 break-words">{message}</p>
        {action ? <div className="mt-2">{action}</div> : null}
      </div>
      {onDismiss ? (
        <Button variant="ghost" size="icon" aria-label="Dismiss error" onClick={onDismiss}>
          <X />
        </Button>
      ) : null}
    </div>
  );
}

export function LoadingState({ label, className }: { label: string; className?: string }) {
  return (
    <p role="status" className={cn('text-muted flex items-center gap-2 text-sm', className)}>
      <LoaderCircle className="size-4 animate-spin" aria-hidden />
      {label}
    </p>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  className,
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'border-border-strong flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed px-6 py-10 text-center',
        className,
      )}
    >
      {icon ? <div className="text-subtle">{icon}</div> : null}
      <p className="text-foreground text-sm font-medium">{title}</p>
      {children ? <div className="text-muted max-w-md text-sm">{children}</div> : null}
    </div>
  );
}
