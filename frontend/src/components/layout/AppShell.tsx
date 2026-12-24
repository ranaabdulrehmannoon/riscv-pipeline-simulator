import { Menu } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { NavLink } from 'react-router';

import { SessionStatusBadge } from '@/components/common/StatusBadge';
import { ThemeToggle } from '@/components/layout/ThemeToggle';
import { NAV_ITEMS } from '@/lib/navigation';
import { cn } from '@/lib/utils';
import { useSimulation } from '@/state/hooks';

/** A processor chip whose five bars are the five pipeline stages, in their diagram colours. */
function Logo() {
  return (
    <div className="flex items-center gap-3">
      <svg viewBox="0 0 40 40" className="size-11 shrink-0" aria-hidden>
        <path
          d="M13 2v5M20 2v5M27 2v5M13 33v5M20 33v5M27 33v5M2 13h5M2 20h5M2 27h5M33 13h5M33 20h5M33 27h5"
          className="stroke-primary"
          strokeWidth="2.5"
          strokeLinecap="round"
        />
        <rect x="6" y="6" width="28" height="28" rx="6" className="fill-primary" />
        <rect x="8.5" y="8.5" width="23" height="23" rx="3" className="fill-surface" />
        <rect x="10" y="10.00" width="8" height="3.4" rx="1.2" className="fill-stage-if" />
        <rect x="13" y="14.15" width="8" height="3.4" rx="1.2" className="fill-stage-id" />
        <rect x="16" y="18.30" width="8" height="3.4" rx="1.2" className="fill-stage-ex" />
        <rect x="19" y="22.45" width="8" height="3.4" rx="1.2" className="fill-stage-mem" />
        <rect x="22" y="26.60" width="8" height="3.4" rx="1.2" className="fill-stage-wb" />
      </svg>
      <p className="text-foreground leading-tight font-semibold">
        <span className="text-primary block text-lg font-bold">RISC-V</span> Pipeline Simulator
      </p>
    </div>
  );
}

/** Shown under the menu button while the sidebar is closed (on wide screens, where it fits). */
function IconRail() {
  return (
    <nav aria-label="Quick navigation" className="fixed top-16 left-3 z-30 hidden lg:block">
      <ul className="flex flex-col gap-1.5">
        {NAV_ITEMS.map(({ to, label, icon: Icon, color }) => (
          <li key={to}>
            <NavLink
              to={to}
              end={to === '/'}
              aria-label={label}
              title={label}
              className={({ isActive }) =>
                cn(
                  'flex size-[2.125rem] items-center justify-center rounded-md transition-colors',
                  isActive ? 'bg-primary/10 ring-primary/40 ring-1' : 'hover:bg-surface-raised',
                )
              }
            >
              <Icon className={cn('size-5', color)} aria-hidden />
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { session } = useSimulation();
  const [sidebarOpen, setSidebarOpen] = useState(true);

  return (
    <div className="relative flex min-h-svh flex-col lg:flex-row">
      <button
        type="button"
        aria-label={sidebarOpen ? 'Hide sidebar' : 'Show sidebar'}
        aria-expanded={sidebarOpen}
        aria-controls="sidebar"
        onClick={() => {
          setSidebarOpen((open) => !open);
        }}
        className={cn(
          'text-muted hover:bg-surface-raised hover:text-foreground absolute z-40 rounded-md p-1.5 transition-colors lg:fixed',
          sidebarOpen
            ? 'top-4 right-3 lg:top-6 lg:right-auto lg:left-[13.5rem]'
            : 'border-border bg-surface top-3 left-3 border lg:top-5',
        )}
      >
        <Menu className="size-5" aria-hidden />
      </button>
      {sidebarOpen ? null : <IconRail />}
      <aside
        id="sidebar"
        className={cn(
          'border-border bg-surface shrink-0 flex-col gap-4 border-b px-4 py-3 lg:sticky lg:top-0 lg:h-svh lg:w-64 lg:border-r lg:border-b-0 lg:py-5',
          sidebarOpen ? 'flex' : 'hidden',
        )}
      >
        <Logo />
        <nav aria-label="Main" className="scrollbar-thin -mx-1 overflow-x-auto lg:overflow-visible">
          <ul className="flex gap-1 lg:flex-col">
            {NAV_ITEMS.map(({ to, label, icon: Icon, color }) => (
              <li key={to}>
                <NavLink
                  to={to}
                  end={to === '/'}
                  className={({ isActive }) =>
                    cn(
                      'flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm whitespace-nowrap transition-colors',
                      isActive
                        ? 'bg-primary/10 text-foreground ring-primary/40 font-semibold ring-1'
                        : 'text-muted hover:bg-surface-raised hover:text-foreground',
                    )
                  }
                >
                  <Icon className={cn('size-[1.125rem] shrink-0', color)} aria-hidden />
                  {label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="border-border mt-auto hidden rounded-lg border p-3 lg:block">
          <p className="text-subtle text-xs font-semibold tracking-wider uppercase">
            Active simulation
          </p>
          {session.live ? (
            <div className="mt-2 space-y-1.5">
              <SessionStatusBadge status={session.live.status} />
              <p className="text-muted font-mono text-xs">cycle {session.live.cycle}</p>
            </div>
          ) : (
            <p className="text-muted mt-1.5 text-xs">None yet</p>
          )}
        </div>
      </aside>
      <main
        className={cn(
          'min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8',
          !sidebarOpen && 'pt-14 lg:pt-5 lg:pl-16',
        )}
      >
        {children}
      </main>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-foreground text-xl font-semibold tracking-tight sm:text-2xl">
          {title}
        </h1>
        {description ? <p className="text-muted mt-1 max-w-3xl text-sm">{description}</p> : null}
      </div>
      <div className="ml-auto flex flex-wrap items-center gap-2">
        {actions}
        <ThemeToggle />
      </div>
    </div>
  );
}
