/**
 * Where did the clock cycles go? One bar split into
 * instructions + 4 + stall cycles + flush cycles, using the backend's numbers.
 * Colours never carry the meaning alone: every segment is also labelled in the legend with its value.
 */
import type { Metrics } from '@/api/schemas';
import { cycleBreakdown, type CycleSegment } from '@/lib/metrics';

const SEGMENT_COLORS: Record<CycleSegment['key'], string> = {
  retired: 'var(--color-chart-main)',
  fill: 'var(--color-chart-fill)',
  data: 'var(--color-chart-data)',
  control: 'var(--color-chart-control)',
};

export function CycleBreakdown({ metrics }: { metrics: Metrics }) {
  const { segments, balanced } = cycleBreakdown(metrics);
  const total = metrics.total_cycles;
  const visible = segments.filter((s) => s.cycles > 0);

  return (
    <figure className="space-y-3">
      <figcaption className="text-foreground text-sm font-medium">
        Where the {total} clock cycles went
      </figcaption>
      {total > 0 ? (
        <div
          className="flex h-7 w-full gap-[2px] overflow-hidden rounded"
          role="img"
          aria-label={segments.map((s) => `${s.label} ${s.cycles}`).join(', ')}
        >
          {visible.map((segment) => (
            <div
              key={segment.key}
              data-testid={`segment-${segment.key}`}
              title={`${segment.label}: ${segment.cycles} cycles (${((segment.cycles / total) * 100).toFixed(1)}%)`}
              className="h-full first:rounded-l last:rounded-r"
              style={{ flexGrow: segment.cycles, backgroundColor: SEGMENT_COLORS[segment.key] }}
            />
          ))}
        </div>
      ) : null}
      <ul className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-xs sm:grid-cols-4">
        {segments.map((segment) => (
          <li key={segment.key} className="flex items-center gap-2">
            <span
              className="size-2.5 shrink-0 rounded-sm"
              style={{ backgroundColor: SEGMENT_COLORS[segment.key] }}
              aria-hidden
            />
            <span className="text-muted">{segment.label}</span>
            <span className="text-foreground ml-auto font-mono">{segment.cycles}</span>
          </li>
        ))}
      </ul>
      <p className="text-muted text-sm" data-testid="cycle-equation">
        {balanced
          ? `Clock cycles = instructions + 4 + stall cycles + flush cycles: ${total} = ${segments.map((s) => s.cycles).join(' + ')} ✓`
          : 'Finish the program to see how the cycles add up.'}
      </p>
    </figure>
  );
}
