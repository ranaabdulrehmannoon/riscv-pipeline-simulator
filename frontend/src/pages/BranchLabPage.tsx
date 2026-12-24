import { ChevronLeft, ChevronRight, GitBranch, Play } from 'lucide-react';
import { useState } from 'react';

import { errorMessage } from '@/api/client';
import type { BranchRecord, PredictorName, SimulationState } from '@/api/schemas';
import { simulationsApi } from '@/api/simulations';
import { EmptyState, ErrorBanner, LoadingState } from '@/components/common/Feedback';
import { PageHeader } from '@/components/layout/AppShell';
import { CounterMeter } from '@/components/prediction/PredictorTable';
import { StateMachine } from '@/components/prediction/StateMachine';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Panel, PanelHeader } from '@/components/ui/panel';
import { Select } from '@/components/ui/select';
import { Slider } from '@/components/ui/slider';
import { PREDICTOR_OPTIONS } from '@/lib/config';
import { formatPercent, hexAddress, humanize } from '@/lib/format';
import { cn } from '@/lib/utils';
import { useWorkspace } from '@/state/hooks';
import { toConfigInput } from '@/state/workspaceModel';

interface Analysis {
  predictor: PredictorName;
  state: SimulationState;
  branches: BranchRecord[];
  textBySeq: ReadonlyMap<number, string>;
}

/** Predictor entries just after branch `index` resolved, rebuilt from the recorded updates. */
function statesAfter(branches: BranchRecord[], index: number): { pc: number; state: string }[] {
  const latest = new Map<number, string>();
  for (const branch of branches.slice(0, index + 1)) {
    if (branch.state_after_update !== null) latest.set(branch.pc, branch.state_after_update);
  }
  return [...latest.entries()].sort(([a], [b]) => a - b).map(([pc, state]) => ({ pc, state }));
}

function BranchDetail({ analysis, index }: { analysis: Analysis; index: number }) {
  const branch = analysis.branches[index];
  if (branch === undefined) return null;
  const text = analysis.textBySeq.get(branch.seq) ?? '';
  const flushed = branch.flushed_seqs.map((seq) => ({
    seq,
    text: analysis.textBySeq.get(seq) ?? '',
  }));
  const direction = (taken: boolean) => (taken ? 'taken' : 'not taken');
  const entries = statesAfter(analysis.branches, index);

  return (
    <div
      className="grid gap-4 p-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"
      data-testid="branch-detail"
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-foreground font-mono text-sm">
            {text} (address {hexAddress(branch.pc)})
          </span>
          {branch.correct ? (
            <Badge tone="success">correct</Badge>
          ) : (
            <Badge tone="danger">wrong</Badge>
          )}
        </div>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
          {(
            [
              [
                'State when predicted',
                branch.state_at_prediction ? humanize(branch.state_at_prediction) : 'no state',
              ],
              ['Prediction', direction(branch.predicted_taken)],
              ['What really happened', direction(branch.actual_taken)],
              ['Predicted in', `cycle ${branch.fetch_cycle} (IF)`],
              ['Checked in', `cycle ${branch.cycle} (${branch.stage})`],
            ] as const
          ).map(([label, value]) => (
            <div key={label}>
              <dt className="text-subtle text-xs">{label}</dt>
              <dd className="text-foreground font-mono text-sm">{value}</dd>
            </div>
          ))}
        </dl>
        <div
          className={cn(
            'rounded-lg border px-3 py-2.5 text-sm',
            branch.redirected ? 'border-danger/40 bg-danger/5' : 'border-border',
          )}
        >
          {branch.redirected && branch.recovery_pc !== null ? (
            <>
              <p className="text-danger font-medium">
                Flush: next fetch from {hexAddress(branch.recovery_pc)} in cycle{' '}
                {String(branch.recovery_cycle)}
              </p>
              {flushed.length > 0 ? (
                <ul
                  className="mt-1.5 space-y-0.5 font-mono text-xs"
                  aria-label="Flushed instructions"
                >
                  {flushed.map((f) => (
                    <li key={f.seq} className="text-foreground/80 line-through">
                      {f.text}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-muted mt-1 text-xs">
                  No instruction had to be removed: the fetch was already at the end of the program.
                </p>
              )}
            </>
          ) : branch.correct ? (
            <p className="text-success">The prediction was correct, so nothing is flushed.</p>
          ) : (
            <p className="text-muted">
              The prediction was wrong, but both ways go to the same instruction, so nothing is
              flushed.
            </p>
          )}
        </div>
        <p className="text-muted text-sm leading-relaxed">{branch.explanation}</p>
      </div>
      <div className="space-y-3">
        <p className="text-subtle text-xs font-semibold tracking-wider uppercase">
          How the predictor learned
        </p>
        <StateMachine
          predictor={analysis.predictor}
          before={branch.state_before_update}
          after={branch.state_after_update}
          actualTaken={branch.actual_taken}
        />
        {branch.state_before_update && branch.state_after_update ? (
          <p className="text-foreground text-sm">
            {humanize(branch.state_before_update)} → {humanize(branch.state_after_update)} because
            the branch was {direction(branch.actual_taken)}
          </p>
        ) : null}
        {branch.state_at_prediction !== branch.state_before_update ? (
          <p className="text-muted text-sm">
            The prediction used {humanize(branch.state_at_prediction ?? '')}. The state changed
            after that, because an earlier branch was checked in between.
          </p>
        ) : null}
        {entries.length > 0 ? (
          <div>
            <p className="text-subtle mt-2 text-xs font-semibold tracking-wider uppercase">
              Saved state of each branch
            </p>
            <ul className="mt-1 space-y-1 font-mono text-xs">
              {entries.map((entry) => (
                <li key={entry.pc} className="flex items-center gap-2">
                  <span className="text-muted w-14">{hexAddress(entry.pc)}</span>
                  <CounterMeter state={entry.state} />
                  <span className="text-foreground">{humanize(entry.state)}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function BranchTable({
  analysis,
  selected,
  onSelect,
}: {
  analysis: Analysis;
  selected: number;
  onSelect: (index: number) => void;
}) {
  const headings = [
    'Branch',
    'Checked in',
    'State when predicted',
    'Prediction',
    'Really',
    'Result',
    'State change',
    'Flushed',
  ];
  return (
    <div className="scrollbar-thin max-h-[24rem] overflow-auto">
      <table className="w-full min-w-[62rem] text-xs whitespace-nowrap" aria-label="Branch history">
        <thead className="bg-surface text-subtle sticky top-0">
          <tr className="border-border border-b">
            {headings.map((heading) => (
              <th key={heading} className="px-3 py-2 text-left font-medium">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="font-mono">
          {analysis.branches.map((b, index) => (
            <tr
              key={b.seq}
              data-testid="branch-row"
              aria-selected={index === selected}
              onClick={() => {
                onSelect(index);
              }}
              className={cn(
                'border-border/50 hover:bg-surface-raised cursor-pointer border-b',
                index === selected && 'bg-accent-violet/10',
              )}
            >
              <td className="text-foreground px-3 py-1.5">{analysis.textBySeq.get(b.seq) ?? ''}</td>
              <td className="px-3 py-1.5">cycle {b.cycle}</td>
              <td className="px-3 py-1.5">
                {b.state_at_prediction ? humanize(b.state_at_prediction) : '—'}
              </td>
              <td className="px-3 py-1.5">{b.predicted_taken ? 'taken' : 'not taken'}</td>
              <td className="px-3 py-1.5">{b.actual_taken ? 'taken' : 'not taken'}</td>
              <td className="px-3 py-1.5">
                {b.correct ? (
                  <Badge tone="success">correct</Badge>
                ) : (
                  <Badge tone="danger">wrong</Badge>
                )}
              </td>
              <td className="px-3 py-1.5">
                {b.state_before_update && b.state_after_update
                  ? `${humanize(b.state_before_update)} → ${humanize(b.state_after_update)}`
                  : '—'}
              </td>
              <td className="px-3 py-1.5">{b.flushed_seqs.length}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function BranchLabPage() {
  const workspace = useWorkspace();
  const [predictor, setPredictor] = useState<PredictorName>(workspace.config.predictor);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [selected, setSelected] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const analyze = async () => {
    setLoading(true);
    setError(null);
    let id: string | null = null;
    try {
      const created = await simulationsApi.create(workspace.source, {
        ...toConfigInput(workspace.config),
        predictor,
      });
      id = created.simulation_id;
      const run = await simulationsApi.run(id);
      const timeline = await simulationsApi.timeline(id);
      setAnalysis({
        predictor,
        state: run.state,
        branches: timeline.branches.filter((e): e is BranchRecord => e.type === 'branch_resolved'),
        textBySeq: new Map(timeline.instructions.map((entry) => [entry.seq, entry.text])),
      });
      setSelected(0);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      // The analysis session is only needed for this one request sequence.
      if (id !== null) simulationsApi.remove(id).catch(() => undefined);
      setLoading(false);
    }
  };

  const metrics = analysis?.state.metrics;
  const count = analysis?.branches.length ?? 0;

  return (
    <>
      <PageHeader
        title="Branch Prediction Lab"
        description="Choose a predictor, run your program, and look at every branch one by one: what was predicted, what really happened, and how the predictor learned."
      />
      <Panel className="mb-4 flex flex-wrap items-end gap-4 p-4">
        <label className="w-60 space-y-1.5">
          <span className="text-muted text-xs">Predictor</span>
          <Select
            label="Predictor"
            value={predictor}
            options={PREDICTOR_OPTIONS}
            onChange={setPredictor}
          />
        </label>
        <Button variant="primary" onClick={() => void analyze()} disabled={loading}>
          <Play aria-hidden /> {loading ? 'Running…' : 'Show branches'}
        </Button>
      </Panel>

      {error ? (
        <ErrorBanner
          message={error}
          onDismiss={() => {
            setError(null);
          }}
        />
      ) : null}
      {loading ? <LoadingState label="Running the program…" /> : null}
      {!loading && analysis === null ? (
        <EmptyState icon={<GitBranch className="size-8" />} title="No branches yet">
          Choose a predictor and press Show branches. It uses the program from the editor.
        </EmptyState>
      ) : null}

      {analysis && metrics && !loading ? (
        <div className="space-y-4">
          <Panel className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-3 lg:grid-cols-6">
            {(
              [
                ['Branches', metrics.branch_count],
                ['Correct', metrics.correct_predictions],
                ['Wrong', metrics.incorrect_predictions],
                ['Accuracy', formatPercent(metrics.prediction_accuracy)],
                ['Flush cycles', metrics.control_hazard_stalls],
                ['Flushed instructions', metrics.wrong_path_instructions_squashed],
              ] as const
            ).map(([label, value]) => (
              <div key={label}>
                <p className="text-subtle text-xs font-semibold tracking-wider uppercase">
                  {label}
                </p>
                <p className="text-foreground mt-0.5 font-mono text-lg">{value}</p>
              </div>
            ))}
          </Panel>

          {count === 0 ? (
            <Panel className="text-muted p-4 text-sm">This program has no branches.</Panel>
          ) : (
            <>
              <Panel>
                <PanelHeader
                  title={`Branch ${selected + 1} of ${count}`}
                  description="Use the arrows to go to the next branch."
                  actions={
                    <div className="flex items-center gap-2">
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label="Previous branch"
                        disabled={selected === 0}
                        onClick={() => {
                          setSelected((i) => i - 1);
                        }}
                      >
                        <ChevronLeft />
                      </Button>
                      <Slider
                        label="Branch"
                        className="w-48"
                        min={0}
                        max={count - 1}
                        value={selected}
                        disabled={count < 2}
                        onChange={setSelected}
                      />
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label="Next branch"
                        disabled={selected >= count - 1}
                        onClick={() => {
                          setSelected((i) => i + 1);
                        }}
                      >
                        <ChevronRight />
                      </Button>
                    </div>
                  }
                />
                <BranchDetail analysis={analysis} index={selected} />
              </Panel>
              <Panel>
                <PanelHeader
                  title="All branches"
                  description="Click a row to see that branch above."
                />
                <BranchTable analysis={analysis} selected={selected} onSelect={setSelected} />
              </Panel>
            </>
          )}
        </div>
      ) : null}
    </>
  );
}
