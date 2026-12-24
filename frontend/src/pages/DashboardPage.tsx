import { ArrowRight, BarChart3, Cpu, FileCode2, GitBranch, Plus } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link, useNavigate } from 'react-router';

import { SessionStatusBadge } from '@/components/common/StatusBadge';
import { MetricsGrid } from '@/components/inspector/ResultsPanel';
import { PageHeader } from '@/components/layout/AppShell';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Panel, PanelHeader } from '@/components/ui/panel';
import { PREDICTOR_LABEL } from '@/lib/config';
import { EXAMPLES } from '@/lib/examples';
import { useSimulation } from '@/state/hooks';
import { useWorkspace } from '@/state/hooks';

const FOCUS_TONE = {
  hazards: 'warning',
  forwarding: 'info',
  branches: 'branch',
  memory: 'blue',
} as const;

function QuickLink({
  to,
  icon,
  title,
  children,
}: {
  to: string;
  icon: ReactNode;
  title: string;
  children: ReactNode;
}) {
  return (
    <Link
      to={to}
      className="card group hover:border-primary/50 flex flex-col gap-2 rounded-xl p-4 transition-colors"
    >
      <div className="text-primary flex items-center justify-between">
        {icon}
        <ArrowRight
          className="text-subtle group-hover:text-primary size-4 transition-colors"
          aria-hidden
        />
      </div>
      <p className="text-foreground text-sm font-semibold">{title}</p>
      <p className="text-muted text-xs leading-relaxed">{children}</p>
    </Link>
  );
}

export function DashboardPage() {
  const workspace = useWorkspace();
  const { session } = useSimulation();
  const navigate = useNavigate();
  const { config } = workspace;

  return (
    <>
      <PageHeader
        title="RISC-V Pipeline Hazard & Branch Prediction Simulator"
        description="See how a five-stage RISC-V processor runs your program, step by step. Explore hazards, stalls, forwarding and branch prediction in every clock cycle."
        actions={
          <Button variant="primary" asChild>
            <Link to="/editor">
              <Plus aria-hidden /> New simulation
            </Link>
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <QuickLink
          to="/editor"
          icon={<FileCode2 className="text-stage-ex size-6" aria-hidden />}
          title="Assembly Editor"
        >
          Write a program or load an example, and choose the settings.
        </QuickLink>
        <QuickLink
          to="/simulator"
          icon={<Cpu className="text-stage-mem size-6" aria-hidden />}
          title="Pipeline Simulator"
        >
          See every instruction move through IF, ID, EX, MEM and WB.
        </QuickLink>
        <QuickLink
          to="/branch-lab"
          icon={<GitBranch className="text-accent-violet size-6" aria-hidden />}
          title="Branch Prediction Lab"
        >
          See every branch: the prediction, the real result and the predictor state.
        </QuickLink>
        <QuickLink
          to="/compare"
          icon={<BarChart3 className="text-warning size-6" aria-hidden />}
          title="Performance Comparison"
        >
          Run the same program with different settings and compare the cycles.
        </QuickLink>
      </div>

      <div className="mt-4 grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <Panel>
          <PanelHeader title="Example programs" description="Click one to open it in the editor." />
          <ul className="divide-border grid divide-y md:grid-cols-2 md:divide-y-0">
            {EXAMPLES.map((example) => (
              <li key={example.id} className="border-border/60 md:border-b md:odd:border-r">
                <button
                  type="button"
                  onClick={() => {
                    workspace.loadExample(example);
                    void navigate('/editor');
                  }}
                  className="hover:bg-surface-raised flex h-full w-full flex-col gap-1.5 px-4 py-3 text-left"
                >
                  <span className="flex items-center gap-2">
                    <span className="text-foreground text-sm font-medium">{example.title}</span>
                    <Badge tone={FOCUS_TONE[example.focus]}>{example.focus}</Badge>
                  </span>
                  <span className="text-muted text-xs leading-relaxed">{example.summary}</span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>

        <div className="flex flex-col gap-4">
          <Panel>
            <PanelHeader
              title="Settings"
              actions={
                <Button size="sm" variant="ghost" asChild>
                  <Link to="/editor">Edit</Link>
                </Button>
              }
            />
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 px-4 py-3 text-sm">
              <dt className="text-muted">Forwarding</dt>
              <dd className="text-foreground">{config.forwarding ? 'On' : 'Off'}</dd>
              <dt className="text-muted">Predictor</dt>
              <dd className="text-foreground">{PREDICTOR_LABEL[config.predictor]}</dd>
            </dl>
          </Panel>

          <Panel>
            <PanelHeader title="Current simulation" />
            <div className="px-4 py-3">
              {session.live ? (
                <div className="space-y-3">
                  <div className="flex items-center gap-2">
                    <SessionStatusBadge status={session.live.status} />
                    <span className="text-muted font-mono text-xs">cycle {session.live.cycle}</span>
                  </div>
                  <MetricsGrid metrics={session.live.metrics} />
                  <Button size="sm" asChild>
                    <Link to="/simulator">Open simulator</Link>
                  </Button>
                </div>
              ) : (
                <p className="text-muted text-sm">
                  No simulation yet. Run a program to see its results here.
                </p>
              )}
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}
