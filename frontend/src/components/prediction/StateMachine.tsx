/**
 * Predictor state machine (SVG). The highlighted states and transition come
 * from one branch's recorded `state_before_update` / `state_after_update`.
 */
import { cn } from '@/lib/utils';

interface MachineState {
  id: string;
  short: string;
  name: string;
  predictsTaken: boolean;
}

const TWO_BIT: readonly MachineState[] = [
  { id: 'strongly_not_taken', short: 'SNT', name: 'Strongly Not Taken', predictsTaken: false },
  { id: 'weakly_not_taken', short: 'WNT', name: 'Weakly Not Taken', predictsTaken: false },
  { id: 'weakly_taken', short: 'WT', name: 'Weakly Taken', predictsTaken: true },
  { id: 'strongly_taken', short: 'ST', name: 'Strongly Taken', predictsTaken: true },
];

const ONE_BIT: readonly MachineState[] = [
  { id: 'not_taken', short: 'NT', name: 'Not Taken', predictsTaken: false },
  { id: 'taken', short: 'T', name: 'Taken', predictsTaken: true },
];

const R = 32;
const Y = 112;
const GAP = 150;
const X0 = 70;

function x(index: number) {
  return X0 + index * GAP;
}

export function StateMachine({
  predictor,
  before,
  after,
  actualTaken,
}: {
  predictor: string;
  before: string | null;
  after: string | null;
  actualTaken: boolean | null;
}) {
  if (predictor !== 'two_bit' && predictor !== 'one_bit') {
    const taken = predictor === 'always_taken';
    return (
      <div className="border-border-strong text-muted rounded-lg border border-dashed px-4 py-6 text-center text-sm">
        <p className="text-foreground font-medium">{taken ? 'Always Taken' : 'Always Not Taken'}</p>
        <p className="mt-1">
          This predictor has no states. It always predicts {taken ? 'taken' : 'not taken'} and never
          learns.
        </p>
      </div>
    );
  }

  const states = predictor === 'two_bit' ? TWO_BIT : ONE_BIT;
  const width = X0 * 2 + GAP * (states.length - 1);
  const height = 236;
  const last = states.length - 1;
  const beforeIndex = states.findIndex((s) => s.id === before);
  const afterIndex = states.findIndex((s) => s.id === after);

  // Which edge did this resolution traverse? Taken moves right (or loops at the top state),
  // not taken moves left (or loops at the bottom state); the 1-bit machine jumps directly.
  const usedEdge =
    beforeIndex === -1 || afterIndex === -1 || actualTaken === null
      ? null
      : beforeIndex === afterIndex
        ? `loop-${actualTaken ? 'T' : 'NT'}-${String(beforeIndex)}`
        : `${actualTaken ? 'T' : 'NT'}-${String(beforeIndex)}-${String(afterIndex)}`;

  const edgeClass = (id: string) =>
    cn(id === usedEdge ? 'stroke-accent-violet' : 'stroke-border-strong');
  const labelClass = (id: string) =>
    cn('font-mono text-xs', id === usedEdge ? 'fill-accent-violet font-semibold' : 'fill-subtle');

  const edges: { id: string; d: string; label: string; lx: number; ly: number }[] = [];
  for (let i = 0; i < last; i += 1) {
    const target = predictor === 'two_bit' ? i + 1 : last;
    if (predictor === 'one_bit' && i > 0) break;
    edges.push({
      id: `T-${String(i)}-${String(target)}`,
      d: `M ${x(i) + R * 0.7} ${Y - R * 0.7} Q ${(x(i) + x(target)) / 2} ${Y - 70} ${x(target) - R * 0.7} ${Y - R * 0.7}`,
      label: 'T',
      lx: (x(i) + x(target)) / 2,
      ly: Y - 58,
    });
    edges.push({
      id: `NT-${String(target)}-${String(i)}`,
      d: `M ${x(target) - R * 0.7} ${Y + R * 0.7} Q ${(x(i) + x(target)) / 2} ${Y + 70} ${x(i) + R * 0.7} ${Y + R * 0.7}`,
      label: 'NT',
      lx: (x(i) + x(target)) / 2,
      ly: Y + 66,
    });
  }
  const loops = [
    { id: `loop-NT-0`, cx: x(0) - R - 10, label: 'NT' },
    { id: `loop-T-${String(last)}`, cx: x(last) + R + 10, label: 'T' },
  ];

  const describe =
    beforeIndex !== -1 && afterIndex !== -1
      ? `${states[beforeIndex]?.name ?? ''} to ${states[afterIndex]?.name ?? ''} after a ${actualTaken ? 'taken' : 'not-taken'} branch`
      : 'no transition selected';

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="block w-full max-w-[40rem]"
      role="img"
      aria-label={`${predictor === 'two_bit' ? '2-bit' : '1-bit'} predictor state machine: ${describe}`}
    >
      <defs>
        <marker
          id="sm-arrow"
          viewBox="0 0 10 10"
          refX="8"
          refY="5"
          markerWidth="6"
          markerHeight="6"
          orient="auto"
        >
          <path d="M0,0 L10,5 L0,10 z" className="fill-border-strong" />
        </marker>
        <marker
          id="sm-arrow-active"
          viewBox="0 0 10 10"
          refX="8"
          refY="5"
          markerWidth="6"
          markerHeight="6"
          orient="auto"
        >
          <path d="M0,0 L10,5 L0,10 z" className="fill-accent-violet" />
        </marker>
      </defs>

      {/* prediction regions */}
      {[false, true].map((taken) => {
        const members = states
          .map((s, i) => ({ s, i }))
          .filter(({ s }) => s.predictsTaken === taken);
        const first = members[0]?.i ?? 0;
        const lastMember = members[members.length - 1]?.i ?? 0;
        return (
          <text
            key={String(taken)}
            x={(x(first) + x(lastMember)) / 2}
            y={18}
            textAnchor="middle"
            className={cn('text-xs tracking-wide uppercase', taken ? 'fill-success' : 'fill-muted')}
          >
            predict {taken ? 'taken' : 'not taken'}
          </text>
        );
      })}

      {edges.map((edge) => (
        <g key={edge.id} data-testid={`edge-${edge.id}`} data-active={edge.id === usedEdge}>
          <path
            d={edge.d}
            fill="none"
            strokeWidth={edge.id === usedEdge ? 2.5 : 1.5}
            className={edgeClass(edge.id)}
            markerEnd={edge.id === usedEdge ? 'url(#sm-arrow-active)' : 'url(#sm-arrow)'}
          />
          <text x={edge.lx} y={edge.ly} textAnchor="middle" className={labelClass(edge.id)}>
            {edge.label}
          </text>
        </g>
      ))}

      {loops.map((loop) => (
        <g key={loop.id} data-testid={`edge-${loop.id}`} data-active={loop.id === usedEdge}>
          <circle
            cx={loop.cx}
            cy={Y}
            r={12}
            fill="none"
            strokeWidth={loop.id === usedEdge ? 2.5 : 1.5}
            className={edgeClass(loop.id)}
          />
          <text x={loop.cx} y={Y + 30} textAnchor="middle" className={labelClass(loop.id)}>
            {loop.label}
          </text>
        </g>
      ))}

      {states.map((state, index) => {
        const isBefore = index === beforeIndex;
        const isAfter = index === afterIndex;
        return (
          <g
            key={state.id}
            data-testid={`state-${state.id}`}
            data-role={isAfter ? 'after' : isBefore ? 'before' : 'idle'}
          >
            <circle
              cx={x(index)}
              cy={Y}
              r={R}
              strokeWidth={isBefore || isAfter ? 2.5 : 1.5}
              strokeDasharray={isBefore && !isAfter ? '5 4' : undefined}
              className={cn(
                isAfter ? 'fill-accent-violet/30 stroke-accent-violet' : 'fill-surface-raised',
                isBefore && !isAfter && 'stroke-accent-violet',
                !isBefore && !isAfter && 'stroke-border-strong',
              )}
            />
            <text
              x={x(index)}
              y={Y + 5}
              textAnchor="middle"
              className="fill-foreground font-mono text-sm font-semibold"
            >
              {state.short}
            </text>
            <text x={x(index)} y={Y + R + 54} textAnchor="middle" className="fill-muted text-xs">
              {state.name}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
