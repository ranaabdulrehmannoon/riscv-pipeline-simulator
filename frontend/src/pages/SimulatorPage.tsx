import { Activity, BarChart3, Cpu, FileCode2, Play } from 'lucide-react';
import { useCallback, useMemo, useState } from 'react';
import { Link } from 'react-router';

import { EmptyState, ErrorBanner, LoadingState } from '@/components/common/Feedback';
import { CycleExplanation } from '@/components/explain/CycleExplanation';
import { InspectorPanel } from '@/components/inspector/Inspector';
import { ResultsPanel } from '@/components/inspector/ResultsPanel';
import { PageHeader } from '@/components/layout/AppShell';
import { PlayControls } from '@/components/pipeline/PlayControls';
import { PipelineTimeline } from '@/components/pipeline/PipelineTimeline';
import { SimulationControls } from '@/components/pipeline/SimulationControls';
import { StageDiagram } from '@/components/pipeline/StageDiagram';
import { Button } from '@/components/ui/button';
import { Panel, PanelHeader } from '@/components/ui/panel';
import { PREDICTOR_LABEL } from '@/lib/config';
import { useSimulation } from '@/state/hooks';
import { useWorkspace } from '@/state/hooks';
import { toConfigInput } from '@/state/workspaceModel';

export function SimulatorPage() {
  const sim = useSimulation();
  const workspace = useWorkspace();
  const { session, displayedSnapshot, displayedCycle } = sim;
  const live = session.live;
  // Stable props, so the memoised diagram components skip busy/idle re-renders.
  const { viewCycle } = sim;
  const selectCycle = useCallback(
    (cycle: number) => {
      void viewCycle(cycle);
    },
    [viewCycle],
  );
  const [replay, setReplay] = useState(0);
  const timeline = session.timeline;
  const instructionTexts = useMemo(
    () => new Map((timeline?.instructions ?? []).map((entry) => [entry.seq, entry.text])),
    [timeline],
  );

  const error = session.error ? (
    <ErrorBanner
      message={session.error.message}
      onDismiss={sim.clearError}
      action={
        session.error.code === 'session_not_found' ? (
          <Button
            size="sm"
            onClick={() => void sim.start(workspace.source, toConfigInput(workspace.config))}
          >
            Start a new simulation
          </Button>
        ) : undefined
      }
    />
  ) : null;

  if (live === null) {
    return (
      <>
        <PageHeader title="Pipeline Simulator" />
        {error}
        {session.busy === 'create' ? (
          <LoadingState label="Creating simulation…" className="mt-6" />
        ) : (
          <EmptyState
            icon={<Cpu className="size-8" />}
            title="No simulation running"
            className="mt-4"
          >
            <p>Start the program from the editor, or open the editor to change it first.</p>
            <div className="mt-4 flex justify-center gap-2">
              <Button
                variant="primary"
                onClick={() => void sim.start(workspace.source, toConfigInput(workspace.config))}
              >
                <Play aria-hidden /> Start simulation
              </Button>
              <Button asChild>
                <Link to="/editor">
                  <FileCode2 aria-hidden /> Open editor
                </Link>
              </Button>
            </div>
          </EmptyState>
        )}
      </>
    );
  }

  const { config } = live;
  return (
    <>
      <PageHeader
        title="Pipeline Simulator"
        description={
          <>
            {session.program?.instructions.length ?? 0} instructions ·{' '}
            {config.forwarding ? 'forwarding on' : 'forwarding off'} ·{' '}
            {PREDICTOR_LABEL[config.predictor]}
          </>
        }
        actions={
          <>
            <Button asChild variant="ghost">
              <Link to="/editor">
                <FileCode2 aria-hidden /> Edit program
              </Link>
            </Button>
            <Button asChild variant="ghost">
              <Link to="/analytics">
                <Activity aria-hidden /> Results
              </Link>
            </Button>
            <Button asChild variant="ghost">
              <Link to="/compare">
                <BarChart3 aria-hidden /> Compare
              </Link>
            </Button>
          </>
        }
      />
      <div className="space-y-4">
        {error}
        <Panel className="p-4">
          <SimulationControls />
        </Panel>

        <Panel>
          <PanelHeader
            title="Datapath"
            actions={
              <PlayControls
                onReplay={() => {
                  setReplay((count) => count + 1);
                }}
                explanation={
                  displayedSnapshot ? (
                    <CycleExplanation snapshot={displayedSnapshot} texts={instructionTexts} />
                  ) : null
                }
              />
            }
            description={
              sim.isHistory
                ? `You are looking back at cycle ${String(displayedCycle)} (the run is at cycle ${live.cycle})`
                : 'Which instruction is in each stage, and which lines it uses'
            }
          />
          <div className="p-3">
            {displayedSnapshot ? (
              <StageDiagram
                snapshot={displayedSnapshot}
                forwarding={config.forwarding}
                replay={replay}
                // While playing, the signals must arrive before the next cycle.
                {...(session.playing ? { signalMs: Math.min(3000, session.speedMs * 0.85) } : {})}
              />
            ) : (
              <LoadingState label={`Loading cycle ${String(displayedCycle)}…`} />
            )}
          </div>
        </Panel>

        <div className="grid gap-4 2xl:grid-cols-[minmax(0,1fr)_24rem]">
          <Panel className="min-w-0 self-start">
            <PanelHeader
              title="Pipeline diagram"
              description="One row per instruction, one column per clock cycle (CC). Brown (orange in dark mode) = stall. Crossed out = ghost instruction from the wrong path, flushed."
            />
            {session.timeline ? (
              <PipelineTimeline
                timeline={session.timeline}
                currentCycle={displayedCycle ?? 0}
                lastCycle={live.cycle}
                onSelectCycle={selectCycle}
              />
            ) : (
              <LoadingState label="Loading diagram…" className="p-4" />
            )}
          </Panel>
          <div className="grid min-w-0 content-start gap-4 lg:grid-cols-2 2xl:grid-cols-1">
            {displayedSnapshot ? (
              <>
                <ResultsPanel live={live} />
                <InspectorPanel snapshot={displayedSnapshot} />
              </>
            ) : null}
          </div>
        </div>
      </div>
    </>
  );
}
