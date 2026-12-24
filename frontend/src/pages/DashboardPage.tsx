import { ArrowRight, BarChart3, Cpu, FileCode2, GitBranch, Play, Plus } from 'lucide-react';
import type { CSSProperties, ReactNode } from 'react';
import { Link, useNavigate } from 'react-router';

import { SessionStatusBadge } from '@/components/common/StatusBadge';
import { MetricsGrid } from '@/components/inspector/ResultsPanel';
import { PageHeader } from '@/components/layout/AppShell';
import { Button } from '@/components/ui/button';
import { Panel, PanelHeader } from '@/components/ui/panel';
import { PREDICTOR_LABEL } from '@/lib/config';
import { EXAMPLES } from '@/lib/examples';
import { useSimulation } from '@/state/hooks';
import { useWorkspace } from '@/state/hooks';
import { toConfigInput } from '@/state/workspaceModel';

const STAGES = [
  {
    name: 'IF',
    title: 'Instruction Fetch',
    text: 'Reads the next instruction from memory at the PC.',
    color: 'var(--color-stage-if)',
  },
  {
    name: 'ID',
    title: 'Instruction Decode',
    text: 'Reads the registers and checks for hazards.',
    color: 'var(--color-stage-id)',
  },
  {
    name: 'EX',
    title: 'Execute',
    text: 'The ALU computes the result and branches are checked.',
    color: 'var(--color-stage-ex)',
  },
  {
    name: 'MEM',
    title: 'Memory',
    text: 'Loads read data memory and stores write to it.',
    color: 'var(--color-stage-mem)',
  },
  {
    name: 'WB',
    title: 'Write Back',
    text: 'Writes the result into the destination register.',
    color: 'var(--color-stage-wb)',
  },
] as const;

/** A navigation card: under the mouse it lifts, takes its own colour and fills its icon. */
function QuickLink({
  to,
  icon,
  title,
  color,
  children,
}: {
  to: string;
  icon: ReactNode;
  title: string;
  color: string;
  children: ReactNode;
}) {
  return (
    <Link
      to={to}
      style={{ '--accent': color } as CSSProperties}
      className="card group flex flex-col gap-2 rounded-xl p-4 transition duration-150 hover:-translate-y-1 hover:border-(--accent) hover:bg-[color-mix(in_srgb,var(--accent)_9%,var(--color-surface))] hover:shadow-lg hover:ring-1 hover:ring-(--accent) focus-visible:border-(--accent) active:translate-y-0 active:shadow-sm motion-reduce:transform-none"
    >
      <div className="mb-1 flex items-center justify-between">
        <span className="flex size-11 items-center justify-center rounded-lg bg-[color-mix(in_srgb,var(--accent)_12%,var(--color-surface))] text-(--accent) transition-colors duration-150 group-hover:bg-(--accent) group-hover:text-on-accent [&_svg]:size-6">
          {icon}
        </span>
        <ArrowRight
          className="text-subtle size-5 transition duration-150 group-hover:translate-x-1 group-hover:text-(--accent) motion-reduce:transform-none"
          aria-hidden
        />
      </div>
      <p className="text-foreground text-base font-semibold transition-colors duration-150 group-hover:text-(--accent)">
        {title}
      </p>
      <p className="text-muted text-sm leading-relaxed">{children}</p>
    </Link>
  );
}

export function DashboardPage() {
  const workspace = useWorkspace();
  const sim = useSimulation();
  const navigate = useNavigate();
  const { config } = workspace;
  const { live } = sim.session;
  const example = EXAMPLES.find(({ id }) => id === workspace.exampleId);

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
          icon={<FileCode2 aria-hidden />}
          title="Assembly Editor"
          color="var(--color-stage-ex)"
        >
          Write a program or load an example, and choose the settings.
        </QuickLink>
        <QuickLink
          to="/simulator"
          icon={<Cpu aria-hidden />}
          title="Pipeline Simulator"
          color="var(--color-stage-mem)"
        >
          See every instruction move through IF, ID, EX, MEM and WB.
        </QuickLink>
        <QuickLink
          to="/branch-lab"
          icon={<GitBranch aria-hidden />}
          title="Branch Prediction Lab"
          color="var(--color-accent-violet)"
        >
          See every branch: the prediction, the real result and the predictor state.
        </QuickLink>
        <QuickLink
          to="/compare"
          icon={<BarChart3 aria-hidden />}
          title="Performance Comparison"
          color="var(--color-warning)"
        >
          Run the same program with different settings and compare the cycles.
        </QuickLink>
      </div>

      <Panel className="mt-4">
        <PanelHeader
          title="The five pipeline stages"
          description="Every instruction passes through these stages, one per clock cycle."
        />
        <ol className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
          {STAGES.map(({ name, title, text, color }) => (
            <li
              key={name}
              className="border-border bg-background rounded-lg border border-t-4 p-3"
              style={{ borderTopColor: color }}
            >
              <p className="font-mono text-lg font-bold" style={{ color }}>
                {name}
              </p>
              <p className="text-foreground text-sm font-semibold">{title}</p>
              <p className="text-muted mt-1 text-xs leading-relaxed">{text}</p>
            </li>
          ))}
        </ol>
      </Panel>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel className="flex min-w-0 flex-col">
          <PanelHeader
            title="Current program"
            description={example?.title ?? 'Your own program'}
            actions={
              <Button size="sm" asChild>
                <Link to="/editor">Edit</Link>
              </Button>
            }
          />
          <pre
            tabIndex={0}
            aria-label="Program source"
            className="scrollbar-thin bg-background text-foreground max-h-56 flex-1 overflow-auto px-4 py-3 font-mono text-xs leading-relaxed"
          >
            {workspace.source.trim() === '' ? 'The program is empty.' : workspace.source}
          </pre>
          <dl className="border-border flex flex-wrap gap-x-8 gap-y-2 border-t px-4 py-3 text-sm">
            <div className="flex gap-2">
              <dt className="text-muted">Forwarding</dt>
              <dd className="text-foreground font-semibold">{config.forwarding ? 'On' : 'Off'}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="text-muted">Predictor</dt>
              <dd className="text-foreground font-semibold">{PREDICTOR_LABEL[config.predictor]}</dd>
            </div>
          </dl>
        </Panel>

        <Panel className="flex min-w-0 flex-col">
          <PanelHeader
            title="Current simulation"
            description={live ? `Cycle ${String(live.cycle)}` : undefined}
            actions={live ? <SessionStatusBadge status={live.status} /> : undefined}
          />
          {live ? (
            <div className="flex flex-1 flex-col justify-between gap-4 p-4">
              <MetricsGrid metrics={live.metrics} />
              <Button variant="primary" className="self-start" asChild>
                <Link to="/simulator">
                  <Cpu aria-hidden /> Open simulator
                </Link>
              </Button>
            </div>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
              <Cpu className="text-primary size-9" aria-hidden />
              <p className="text-muted text-sm">
                No simulation yet. Run the program to see its results here.
              </p>
              <Button
                variant="primary"
                onClick={() => {
                  void sim.start(workspace.source, toConfigInput(config));
                  void navigate('/simulator');
                }}
              >
                <Play aria-hidden /> Run this program
              </Button>
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}
