/** The state the branch predictor has saved for each branch. */
import type { PredictorSnapshot } from '@/api/schemas';
import { hexAddress, humanize } from '@/lib/format';
import { cn } from '@/lib/utils';

const TWO_BIT_ORDER = ['strongly_not_taken', 'weakly_not_taken', 'weakly_taken', 'strongly_taken'];

/** A 2-bit counter drawn as four cells, filled up to its current value. */
export function CounterMeter({ state }: { state: string }) {
  const level = TWO_BIT_ORDER.indexOf(state);
  if (level === -1) return null;
  return (
    <span className="inline-flex gap-0.5" role="img" aria-label={`counter value ${level}`}>
      {[0, 1, 2, 3].map((cell) => (
        <span
          key={cell}
          className={cn(
            'h-3 w-2.5 rounded-sm',
            cell <= level
              ? level >= 2
                ? 'bg-accent-violet'
                : 'bg-accent-violet/50'
              : 'bg-surface-sunken ring-border ring-1',
          )}
        />
      ))}
    </span>
  );
}

export function PredictorTable({ predictor }: { predictor: PredictorSnapshot }) {
  if (predictor.entries.length === 0) {
    return (
      <p className="text-muted px-3 py-4 text-sm">
        {predictor.initial_state === null
          ? 'This predictor always gives the same answer, so it saves nothing.'
          : `No branch has been checked yet. A new branch starts with ${humanize(predictor.initial_state)}.`}
      </p>
    );
  }
  return (
    <table className="w-full text-xs" aria-label="Predictor table">
      <thead className="text-subtle">
        <tr>
          <th className="px-3 py-1.5 text-left font-medium">Branch address</th>
          <th className="px-3 py-1.5 text-left font-medium">Saved state</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {predictor.entries.map((entry) => (
          <tr key={entry.index} className="border-border/40 border-t">
            <td className="px-3 py-1.5">{entry.pcs.map((pc) => hexAddress(pc)).join(', ')}</td>
            <td className="px-3 py-1.5">
              <span className="flex items-center gap-2">
                <CounterMeter state={entry.state} />
                {humanize(entry.state)}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
