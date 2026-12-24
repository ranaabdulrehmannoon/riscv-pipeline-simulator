import { BarChart3, FastForward, GitBranch, Play } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router';

import { errorMessage } from '@/api/client';
import type { MetricsResponse } from '@/api/schemas';
import { simulationsApi } from '@/api/simulations';
import { CycleBreakdown } from '@/components/analytics/CycleBreakdown';
import { EmptyState, ErrorBanner, LoadingState } from '@/components/common/Feedback';
import { SessionStatusBadge } from '@/components/common/StatusBadge';
import { PageHeader } from '@/components/layout/AppShell';
import { Button } from '@/components/ui/button';
import { Panel, PanelHeader } from '@/components/ui/panel';
import { PREDICTOR_LABEL } from '@/lib/config';
import { METRIC_GROUPS } from '@/lib/metrics';
import { useSimulation, useWorkspace } from '@/state/hooks';
import { toConfigInput } from '@/state/workspaceModel';

/**
 * All results of the current run, read from the backend. Nothing is estimated.
 */
export function AnalyticsPage() {
  const sim = useSimulation();
  const workspace = useWorkspace();
  const live = sim.session.live;
  const simulationId = sim.session.simulationId;
  const [report, setReport] = useState<MetricsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Re-read the authoritative metrics whenever the engine's cycle changes .
  const liveCycle = live?.cycle;
  useEffect(() => {
    if (simulationId === null || liveCycle === undefined) return undefined;
    let cancelled = false;
    simulationsApi.metrics(simulationId).then(
      (response) => {
        if (cancelled) return;
        setReport(response);
        setError(null);
      },
      (cause: unknown) => {
        if (!cancelled) setError(errorMessage(cause));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [simulationId, liveCycle]);

  const startAndRun = async () => {
    const failure = await sim.start(workspace.source, toConfigInput(workspace.config));
    if (failure === null) await sim.runToEnd();
  };

  if (live === null || simulationId === null) {
    return (
      <>
        <PageHeader title="Performance Analytics" />
        {sim.session.error ? (
          <ErrorBanner message={sim.session.error.message} onDismiss={sim.clearError} />
        ) : null}
        <EmptyState icon={<BarChart3 className="size-8" />} title="No results yet" className="mt-4">
          <p>Run your program to see its results here.</p>
          <Button
            variant="primary"
            className="mt-4"
            onClick={() => void startAndRun()}
            disabled={sim.session.busy !== null}
          >
            <Play aria-hidden /> Run current program
          </Button>
        </EmptyState>
      </>
    );
  }

  const metrics = report?.simulation_id === simulationId ? report.metrics : null;
  const { config } = live;

  return (
    <>
      <PageHeader
        title="Performance Analytics"
        description={
          <>
            Results of your program · {config.forwarding ? 'forwarding on' : 'forwarding off'} ·{' '}
            {PREDICTOR_LABEL[config.predictor]}
          </>
        }
        actions={
          <>
            <Button asChild>
              <Link to="/compare">
                <BarChart3 aria-hidden /> Compare settings
              </Link>
            </Button>
            <Button asChild>
              <Link to="/branch-lab">
                <GitBranch aria-hidden /> Branch Prediction
              </Link>
            </Button>
          </>
        }
      />
      {error ? (
        <ErrorBanner
          message={error}
          onDismiss={() => {
            setError(null);
          }}
        />
      ) : null}

      {metrics === null ? (
        <LoadingState label="Loading results…" />
      ) : (
        <div className="space-y-4">
          <Panel className="flex flex-wrap items-center gap-3 px-4 py-3">
            <SessionStatusBadge status={report?.status ?? live.status} />
            <span className="text-muted text-sm">
              Cycle <span className="text-foreground font-mono">{report?.cycle}</span>
              {metrics.partial
                ? '. The program is not finished, so these are the results so far.'
                : '. The program is finished.'}
            </span>
            {!live.finished ? (
              <Button
                size="sm"
                className="ml-auto"
                onClick={() => void sim.runToEnd()}
                disabled={sim.session.busy !== null}
              >
                <FastForward aria-hidden /> Run to end
              </Button>
            ) : null}
          </Panel>

          <Panel className="p-4">
            <CycleBreakdown metrics={metrics} />
          </Panel>

          <div className="grid gap-4 xl:grid-cols-2">
            {METRIC_GROUPS.map((group) => (
              <Panel key={group.title}>
                <PanelHeader title={group.title} />
                <dl className="divide-border divide-y">
                  {group.metrics.map((metric) => (
                    <div
                      key={metric.key}
                      className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 px-4 py-2.5"
                      data-testid={`metric-${metric.key}`}
                    >
                      <dt>
                        <p className="text-foreground text-sm">{metric.label}</p>
                        <p className="text-subtle text-xs leading-relaxed">{metric.definition}</p>
                      </dt>
                      <dd
                        className="text-foreground self-center font-mono text-lg"
                        data-testid={`metric-value-${metric.key}`}
                      >
                        {metric.format(metrics)}
                      </dd>
                    </div>
                  ))}
                </dl>
              </Panel>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
