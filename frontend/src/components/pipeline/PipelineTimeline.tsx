/**
 * Instruction x cycle pipeline diagram from the backend timeline.
 *
 * Squashed (wrong-path) instructions are drawn as faded ghost rows. For long
 * runs a window of cycles around the displayed cycle is shown, so cells stay
 * readable instead of shrinking.
 */
import { memo } from 'react';

import type { StageName, TimelineEntry, TimelineResponse } from '@/api/schemas';
import { TIMELINE_WINDOW, cycleWindow } from '@/lib/timeline';
import { cn } from '@/lib/utils';

const STAGE_CLASS: Record<StageName, string> = {
  IF: 'bg-stage-if text-on-accent',
  ID: 'bg-stage-id text-on-accent',
  EX: 'bg-stage-ex text-on-accent',
  MEM: 'bg-stage-mem text-on-accent',
  WB: 'bg-stage-wb text-on-accent',
};

function Cell({ entry, cycle }: { entry: TimelineEntry; cycle: number }) {
  const visit = entry.visits.find((v) => v.cycle === cycle);
  if (!visit) return <td className="border-border/40 border-l" />;
  const stalled = visit.status === 'stalled';
  const squashed = visit.status === 'squashed';
  return (
    <td className="border-border/40 border-l p-0.5">
      <span
        className={cn(
          'flex h-6 items-center justify-center rounded font-mono text-xs font-semibold',
          STAGE_CLASS[visit.stage],
          stalled && 'bg-warning text-on-accent',
          squashed && 'text-danger bg-danger/10 ring-danger ring-1 ring-inset line-through',
        )}
        title={`${entry.text} — ${visit.stage}${stalled ? ' (stalled)' : ''}${squashed ? ' (flushed)' : ''} in cycle ${cycle}`}
      >
        {visit.stage}
      </span>
    </td>
  );
}

/** Memoised: re-renders only when the timeline window or the displayed cycle changes. */
export const PipelineTimeline = memo(function PipelineTimeline({
  timeline,
  currentCycle,
  lastCycle,
  onSelectCycle,
}: {
  timeline: TimelineResponse;
  currentCycle: number;
  lastCycle: number;
  onSelectCycle: (cycle: number) => void;
}) {
  if (lastCycle === 0) {
    return <p className="text-muted px-4 py-6 text-sm">Press "Next" to start the diagram.</p>;
  }
  const [first, last] = cycleWindow(currentCycle, lastCycle);
  const cycles = Array.from({ length: last - first + 1 }, (_, i) => first + i);
  const rows = timeline.instructions.filter((entry) =>
    entry.visits.some((v) => v.cycle >= first && v.cycle <= last),
  );

  return (
    <div>
      {lastCycle > TIMELINE_WINDOW ? (
        <p className="text-muted px-4 pt-2 text-xs">
          Showing cycles {first} to {last} of {lastCycle}.
        </p>
      ) : null}
      <div className="scrollbar-thin max-h-[22rem] overflow-auto">
        <table
          className="w-max border-separate border-spacing-0 text-xs"
          aria-label="Pipeline diagram"
        >
          <thead className="bg-surface sticky top-0 z-10">
            <tr>
              <th className="bg-surface sticky left-0 z-20 min-w-48 px-3 py-2 text-left font-medium text-muted">
                Instruction
              </th>
              {cycles.map((cycle) => (
                <th key={cycle} className="w-12 p-0 font-normal">
                  <button
                    type="button"
                    onClick={() => {
                      onSelectCycle(cycle);
                    }}
                    aria-label={`View cycle ${cycle}`}
                    aria-pressed={cycle === currentCycle}
                    className={cn(
                      'w-12 py-2 font-mono text-xs text-subtle hover:text-foreground',
                      cycle === currentCycle && 'text-primary bg-primary/10 font-semibold',
                    )}
                  >
                    CC{cycle}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((entry) => {
              const ghost = entry.fate === 'squashed';
              return (
                <tr
                  key={entry.seq}
                  className={cn(ghost && 'opacity-65')}
                  data-testid={ghost ? 'ghost-row' : 'instruction-row'}
                >
                  <th
                    scope="row"
                    className="bg-surface border-border/40 sticky left-0 z-10 border-t px-3 py-1 text-left font-normal"
                  >
                    <span className={cn('font-mono text-foreground', ghost && 'line-through')}>
                      {entry.text}
                    </span>
                    {ghost ? (
                      <span className="text-danger ml-2 text-xs">ghost (flushed)</span>
                    ) : null}
                  </th>
                  {cycles.map((cycle) => (
                    <Cell key={cycle} entry={entry} cycle={cycle} />
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
});
