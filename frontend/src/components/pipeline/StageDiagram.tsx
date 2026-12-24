/**
 * The pipelined datapath for one cycle: the instruction in each stage is written
 * on top, and below it are only the main parts and the lines that matter.
 *
 * Everything shown comes from one backend snapshot. A line is drawn dark when
 * the instruction in that stage uses it, teal when a value is forwarded,
 * brown for a stall and red for a flush. Nothing is computed here.
 */
import {
  createContext,
  memo,
  useContext,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from 'react';

import type { EventOf, Snapshot, StageName, StageView } from '@/api/schemas';
import { hexAddress, toSigned32 } from '@/lib/format';

import { useSignalClock } from './useSignalClock';

const WIDTH = 1180;
const HEIGHT = 492;

const STAGE_TITLE: Record<StageName, string> = {
  IF: 'Instruction Fetch',
  ID: 'Instruction Decode',
  EX: 'Execute',
  MEM: 'Memory',
  WB: 'Write Back',
};
const STAGE_COLOR: Record<StageName, string> = {
  IF: 'var(--color-stage-if)',
  ID: 'var(--color-stage-id)',
  EX: 'var(--color-stage-ex)',
  MEM: 'var(--color-stage-mem)',
  WB: 'var(--color-stage-wb)',
};
/** Left and right edge of each stage's column. */
const COLUMN: Record<StageName, readonly [number, number]> = {
  IF: [12, 254],
  ID: [288, 484],
  EX: [518, 758],
  MEM: [792, 966],
  WB: [1000, 1168],
};
/** The four pipeline registers between the columns. */
const LATCHES = [
  { key: 'if_id', label: 'IF/ID', x: 262 },
  { key: 'id_ex', label: 'ID/EX', x: 492 },
  { key: 'ex_mem', label: 'EX/MEM', x: 766 },
  { key: 'mem_wb', label: 'MEM/WB', x: 974 },
] as const;
const LATCH_W = 18;
const LATCH_TOP = 158;
const LATCH_BOTTOM = 408;

/** Slow enough to follow every signal by eye. */
const SIGNAL_MS = 3000;

type LineTone = 'idle' | 'used' | 'forward' | 'stall' | 'control';
const LINE_COLOR: Record<LineTone, string> = {
  idle: 'var(--color-border-strong)',
  used: 'var(--color-foreground)',
  forward: 'var(--color-primary)',
  stall: 'var(--color-warning)',
  control: 'var(--color-accent-blue)',
};

/** One run of the signals: a new run (next cycle, or Replay) redraws every line in use. */
const RunContext = createContext({ id: '', ms: SIGNAL_MS });

/** The part of the cycle in which a signal travels: 0 is the start, 1 is the end. */
type Span = readonly [start: number, end: number];

function Line({ d, tone, span = [0, 1] }: { d: string; tone: LineTone; span?: Span }) {
  const { id, ms } = useContext(RunContext);
  if (tone === 'idle') {
    return (
      <path
        d={d}
        fill="none"
        stroke={LINE_COLOR.idle}
        strokeWidth={1.25}
        strokeLinejoin="round"
        markerEnd="url(#arrow-idle)"
      />
    );
  }
  const thick = tone === 'forward' || tone === 'stall';
  const [start, end] = span;
  const timing: CSSProperties = {
    animationDelay: `${(start * ms).toFixed(0)}ms`,
    animationDuration: `${((end - start) * ms).toFixed(0)}ms`,
  };
  const stroke = {
    d,
    fill: 'none',
    stroke: LINE_COLOR[tone],
    strokeWidth: thick ? 6 : 3,
    strokeLinejoin: 'round',
  } as const;
  return (
    <g key={id}>
      {/* The empty track, which fills as the signal travels along it. */}
      <path {...stroke} strokeOpacity={0.22} />
      <path
        {...stroke}
        pathLength={1}
        className="signal-line"
        style={timing}
        markerEnd={`url(#arrow-${tone})`}
      />
      <path
        d={thick ? 'M-10,-9 L8,0 L-10,9 z' : 'M-7,-7 L7,0 L-7,7 z'}
        className="signal-head"
        style={{ ...timing, offsetPath: `path("${d}")` }}
        fill={LINE_COLOR[tone]}
      />
    </g>
  );
}

function Label({
  x,
  y,
  color = 'var(--color-foreground)',
  anchor = 'middle',
  mono = false,
  bold = false,
  children,
}: {
  x: number;
  y: number;
  color?: string;
  anchor?: 'start' | 'middle' | 'end';
  mono?: boolean;
  bold?: boolean;
  children: ReactNode;
}) {
  return (
    <text
      x={x}
      y={y}
      textAnchor={anchor}
      fill={color}
      fontSize={13}
      fontWeight={bold ? 700 : 500}
      fontFamily={mono ? 'var(--font-mono)' : undefined}
    >
      {children}
    </text>
  );
}

/** Fill and outline of a hardware part: coloured when an instruction is using it. */
function partStyle(stage: StageName, active: boolean) {
  return {
    fill: active
      ? `color-mix(in srgb, ${STAGE_COLOR[stage]} 14%, var(--color-surface))`
      : 'var(--color-surface)',
    stroke: active ? STAGE_COLOR[stage] : 'var(--color-border-strong)',
    strokeWidth: active ? 2 : 1.5,
  };
}

function Mux({ x, y, h, stage, active }: MuxProps) {
  return (
    <g>
      <rect x={x} y={y} width={24} height={h} rx={12} {...partStyle(stage, active)} />
      {['M', 'u', 'x'].map((letter, index) => (
        <text
          key={letter}
          x={x + 12}
          y={y + h / 2 - 8 + index * 13}
          textAnchor="middle"
          fontSize={12}
          fontWeight={600}
          fill="var(--color-foreground)"
        >
          {letter}
        </text>
      ))}
    </g>
  );
}
interface MuxProps {
  x: number;
  y: number;
  h: number;
  stage: StageName;
  active: boolean;
}

function truncate(text: string, max = 21): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

/** The one short note under an instruction: only shown when something special happens. */
function stageNote(view: StageView, snapshot: Snapshot): { text: string; color: string } | null {
  if (view.kind === 'bubble') return { text: 'bubble', color: 'var(--color-warning)' };
  if (view.kind === 'empty') return null;
  if (view.status === 'squashed') {
    return { text: 'FLUSHED (wrong path)', color: 'var(--color-danger)' };
  }
  if (view.status === 'stalled') {
    const stall = snapshot.events.find((e) => e.type === 'stall');
    const registers = stall?.registers.map((r) => `x${r}`).join(', ');
    return {
      text: view.stage === 'ID' && registers ? `STALL: waits for ${registers}` : 'STALL',
      color: 'var(--color-warning)',
    };
  }
  for (const event of snapshot.events) {
    if (event.type === 'branch_resolved' && event.seq === view.seq) {
      return event.correct
        ? { text: 'prediction correct', color: 'var(--color-success)' }
        : { text: 'prediction wrong', color: 'var(--color-danger)' };
    }
    if (event.type === 'fault' && event.seq === view.seq) {
      return { text: 'ERROR', color: 'var(--color-danger)' };
    }
  }
  if (view.speculative) return { text: 'predicted path', color: 'var(--color-accent-violet)' };
  return null;
}

/** The instruction (or nop) written above its stage. */
function StageCard({ view, snapshot }: { view: StageView; snapshot: Snapshot }) {
  const [left, right] = COLUMN[view.stage];
  const center = (left + right) / 2;
  const note = stageNote(view, snapshot);
  const isInstruction = view.kind === 'instruction';
  const flushed = view.status === 'squashed';
  const stalled = view.status === 'stalled';
  const outline = flushed
    ? 'var(--color-danger)'
    : stalled || view.kind === 'bubble'
      ? 'var(--color-warning)'
      : isInstruction
        ? STAGE_COLOR[view.stage]
        : 'var(--color-border-strong)';
  return (
    <g data-testid={`stage-${view.stage}`} data-kind={view.kind} data-status={view.status ?? ''}>
      <Label x={center} y={16} color={STAGE_COLOR[view.stage]} bold>
        {view.stage}: {STAGE_TITLE[view.stage]}
      </Label>
      <rect
        x={left}
        y={26}
        width={right - left}
        height={58}
        rx={8}
        fill={
          isInstruction || view.kind === 'bubble'
            ? 'var(--color-surface)'
            : 'var(--color-background)'
        }
        stroke={outline}
        strokeWidth={isInstruction ? 2 : 1.5}
        strokeDasharray={isInstruction && !flushed ? undefined : '6 4'}
      />
      <text
        key={`${view.kind}-${String(view.seq)}`}
        className="stage-enter"
        x={center}
        y={note ? 51 : 60}
        textAnchor="middle"
        fontSize={13.5}
        fontWeight={600}
        fontFamily="var(--font-mono)"
        fill={isInstruction ? 'var(--color-foreground)' : 'var(--color-subtle)'}
        textDecoration={flushed ? 'line-through' : undefined}
      >
        {isInstruction ? truncate(view.text ?? '') : view.kind === 'bubble' ? 'nop' : 'empty'}
      </text>
      {note ? (
        <Label x={center} y={73} color={note.color} bold>
          {note.text}
        </Label>
      ) : null}
    </g>
  );
}

type Forward = EventOf<'forward'>;

/** A forwarded value, drawn over the datapath as one thick line with its value. */
function ForwardLine({ events }: { events: Forward[] }) {
  const first = events[0];
  if (first === undefined || first.path === 'EX/MEM->ID') return null;
  const fromMem = first.path === 'EX/MEM->EX';
  // MEM: from the EX/MEM output. WB: from the output of the last Mux.
  const source = fromMem ? 'M 802 290 V 142' : 'M 1090 290 V 112';
  const x = fromMem ? 544 : 530;
  const targets = [...new Set(events.map((e) => e.operand))];
  const values = [...new Set(events.map((e) => `x${e.register} = ${toSigned32(e.value)}`))];
  const muxY = { rs1: fromMem ? 278 : 246, rs2: fromMem ? 344 : 312 };
  return (
    <g data-testid="forward-arrow" data-path={first.path}>
      {targets.map((operand) => (
        <Line
          key={operand}
          tone="forward"
          span={[0, 0.5]}
          d={`${source} H ${x} V ${muxY[operand]} H 560`}
        />
      ))}
      <Label
        x={fromMem ? 560 : 820}
        y={fromMem ? 134 : 104}
        anchor="start"
        color="var(--color-primary)"
        bold
      >
        forward from {fromMem ? 'MEM' : 'WB'} to EX: {values.join(', ')}
      </Label>
    </g>
  );
}

/** Same colours as in the diagram, so the legend can be matched at a glance. */
const LEGEND = [
  { text: 'line in use', color: LINE_COLOR.used, width: 4 },
  { text: 'forwarding', color: LINE_COLOR.forward, width: 8 },
  { text: 'stall', color: LINE_COLOR.stall, width: 8 },
] as const;

/** Memoised: the page re-renders for busy/idle changes that do not alter the snapshot. */
export const StageDiagram = memo(function StageDiagram({
  snapshot,
  forwarding = true,
  signalMs = SIGNAL_MS,
  replay = 0,
}: {
  snapshot: Snapshot;
  /** With forwarding off there is no Forwarding unit to draw. */
  forwarding?: boolean;
  /** How long the signals take to travel through a stage. */
  signalMs?: number;
  /** Change this number to show the signals of the same cycle again. */
  replay?: number;
}) {
  const svg = useRef<SVGSVGElement>(null);
  // Kept for the whole run: a new playback speed must not make running signals jump.
  const id = `${String(snapshot.cycle)}-${String(replay)}`;
  const [run, setRun] = useState({ id, ms: signalMs });
  if (run.id !== id) setRun({ id, ms: signalMs });
  useSignalClock(svg, run.id, run.ms);

  const at = Object.fromEntries(snapshot.stages.map((v) => [v.stage, v])) as Record<
    StageName,
    StageView
  >;
  const uses = (stage: StageName) => at[stage].kind === 'instruction';
  const tone = (active: boolean): LineTone => (active ? 'used' : 'idle');
  const opcode = (stage: StageName) =>
    uses(stage) ? (at[stage].text ?? '').trim().split(/\s/)[0] : undefined;

  const stall = snapshot.events.find((e) => e.type === 'stall');
  const flush = snapshot.events.find((e): e is EventOf<'flush'> => e.type === 'flush');
  const prediction = snapshot.events.find((e) => e.type === 'branch_predicted');
  const forwards = snapshot.events.filter((e): e is Forward => e.type === 'forward');
  const fromMem = forwards.filter((e) => e.path === 'EX/MEM->EX');
  const fromWb = forwards.filter((e) => e.path === 'MEM/WB->EX');
  const write = snapshot.events.find(
    (e): e is EventOf<'register_write'> => e.type === 'register_write' && !e.discarded,
  );

  const isLoad = opcode('MEM') === 'lw';
  const isStore = opcode('MEM') === 'sw';
  // The ALU result goes around the memory for add, sub, addi, ...
  const skipsMemory = uses('MEM') && !isLoad && !isStore && !opcode('MEM')?.startsWith('b');
  const summary = snapshot.stages
    .map((v) => `${v.stage}: ${v.kind === 'instruction' ? (v.text ?? '') : v.kind}`)
    .join('; ');

  return (
    <RunContext value={run}>
      <div className="scrollbar-thin overflow-x-auto">
        <svg
          ref={svg}
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          className="block w-full min-w-[920px]"
          role="img"
          aria-label={`Pipeline at cycle ${snapshot.cycle}. ${summary}`}
        >
          <defs>
            {(Object.keys(LINE_COLOR) as LineTone[]).map((name) => (
              <marker
                key={name}
                id={`arrow-${name}`}
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth={name === 'forward' || name === 'stall' ? 16 : name === 'idle' ? 9 : 12}
                markerHeight={
                  name === 'forward' || name === 'stall' ? 16 : name === 'idle' ? 9 : 12
                }
                markerUnits="userSpaceOnUse"
                orient="auto"
              >
                <path d="M0,0 L10,5 L0,10 z" fill={LINE_COLOR[name]} />
              </marker>
            ))}
          </defs>

          {flush ? (
            <g data-testid="flush-bracket">
              <rect
                x={4}
                y={92}
                width={470}
                height={396}
                rx={12}
                fill="var(--color-danger)"
                fillOpacity={0.06}
                stroke="var(--color-danger)"
                strokeDasharray="6 4"
                strokeWidth={1.5}
              />
              <Label x={16} y={478} anchor="start" color="var(--color-danger)" bold>
                FLUSH: next fetch from {hexAddress(flush.redirect_pc)} in cycle{' '}
                {flush.recovery_cycle}
              </Label>
            </g>
          ) : null}

          {snapshot.stages.map((view) => (
            <StageCard key={view.stage} view={view} snapshot={snapshot} />
          ))}

          {/* Pipeline registers */}
          {LATCHES.map(({ key, label, x }) => {
            const held = key === 'if_id' && stall !== undefined;
            return (
              <g key={key} data-testid={`latch-${key}`}>
                <rect
                  x={x}
                  y={LATCH_TOP}
                  width={LATCH_W}
                  height={LATCH_BOTTOM - LATCH_TOP}
                  fill={held ? 'var(--color-warning)' : 'var(--color-latch)'}
                  fillOpacity={held ? 0.3 : 1}
                  stroke={held ? 'var(--color-warning)' : 'var(--color-accent-blue)'}
                  strokeWidth={1.5}
                />
                <Label x={x + LATCH_W / 2} y={LATCH_BOTTOM + 18} bold>
                  {label}
                </Label>
              </g>
            );
          })}

          {/* IF: branch predictor -> PC -> instruction memory */}
          <Line d="M 84 290 H 130" span={[0, 0.5]} tone={tone(uses('IF'))} />
          <Line d="M 232 290 H 262" span={[0.5, 1]} tone={tone(uses('IF'))} />
          <Line d="M 53 358 V 322" span={[0, 0.4]} tone={prediction ? 'used' : 'idle'} />
          <rect
            x={22}
            y={258}
            width={62}
            height={62}
            rx={4}
            {...partStyle('IF', uses('IF'))}
            {...(stall ? { stroke: LINE_COLOR.stall } : {})}
          />
          <Label x={53} y={283} bold>
            PC
          </Label>
          <Label x={53} y={304} mono>
            {hexAddress(snapshot.fetch_pc)}
          </Label>
          <rect x={132} y={232} width={100} height={116} rx={4} {...partStyle('IF', uses('IF'))} />
          <Label x={182} y={286}>
            Instruction
          </Label>
          <Label x={182} y={304}>
            memory
          </Label>
          <rect
            x={22}
            y={360}
            width={210}
            height={48}
            rx={16}
            fill={
              prediction
                ? 'color-mix(in srgb, var(--color-accent-violet) 12%, var(--color-surface))'
                : 'var(--color-surface)'
            }
            stroke="var(--color-accent-violet)"
            strokeWidth={1.5}
          />
          <Label x={127} y={prediction ? 380 : 389} color="var(--color-accent-violet)" bold>
            Branch predictor
          </Label>
          {prediction ? (
            <Label x={127} y={398} color="var(--color-accent-violet)">
              predicts {prediction.predicted_taken ? 'taken' : 'not taken'}
            </Label>
          ) : null}

          {/* ID: control and registers */}
          <Line d="M 280 272 H 330" span={[0, 0.4]} tone={tone(uses('ID'))} />
          <Line d="M 302 272 V 192 H 348" span={[0.1, 0.5]} tone={tone(uses('ID'))} />
          <Line d="M 426 192 H 492" span={[0.5, 1]} tone={uses('ID') ? 'control' : 'idle'} />
          <Line d="M 446 262 H 492" span={[0.5, 1]} tone={tone(uses('ID'))} />
          <Line d="M 446 328 H 492" span={[0.5, 1]} tone={tone(uses('ID'))} />
          <ellipse
            cx={387}
            cy={192}
            rx={38}
            ry={26}
            fill="var(--color-surface)"
            stroke={uses('ID') ? 'var(--color-accent-blue)' : 'var(--color-border-strong)'}
            strokeWidth={1.75}
          />
          <Label x={387} y={197} color="var(--color-accent-blue)" bold>
            Control
          </Label>
          <rect x={332} y={236} width={114} height={116} rx={4} {...partStyle('ID', uses('ID'))} />
          <Label x={389} y={299}>
            Registers
          </Label>

          {/* Hazard detection unit: stops PC and IF/ID, puts a nop into EX */}
          <g data-testid="hazard-unit" data-active={stall !== undefined}>
            <Line d="M 306 120 H 53 V 256" span={[0, 0.8]} tone={stall ? 'stall' : 'idle'} />
            <Line d="M 306 132 H 271 V 158" span={[0, 0.8]} tone={stall ? 'stall' : 'idle'} />
            <Line d="M 466 120 H 501 V 158" span={[0, 0.8]} tone={stall ? 'stall' : 'idle'} />
            <rect
              x={306}
              y={100}
              width={160}
              height={40}
              rx={16}
              fill={
                stall
                  ? 'color-mix(in srgb, var(--color-warning) 14%, var(--color-surface))'
                  : 'var(--color-surface)'
              }
              stroke={stall ? 'var(--color-warning)' : 'var(--color-accent-blue)'}
              strokeWidth={stall ? 2.5 : 1.5}
            />
            <Label
              x={386}
              y={125}
              color={stall ? 'var(--color-warning)' : 'var(--color-accent-blue)'}
              bold
            >
              Hazard detection unit
            </Label>
            {stall ? (
              <>
                <Label x={62} y={112} anchor="start" color="var(--color-warning)" bold>
                  PC and IF/ID do not change
                </Label>
                <Label x={496} y={112} color="var(--color-warning)" bold>
                  nop
                </Label>
              </>
            ) : null}
          </g>

          {/* EX: two Muxes and the ALU */}
          <Line d="M 510 262 H 560" span={[0, 0.5]} tone={tone(uses('EX'))} />
          <Line d="M 510 328 H 560" span={[0, 0.5]} tone={tone(uses('EX'))} />
          <Line d="M 586 262 H 634" span={[0.5, 0.75]} tone={tone(uses('EX'))} />
          <Line d="M 586 328 H 634" span={[0.5, 0.75]} tone={tone(uses('EX'))} />
          <Line d="M 704 290 H 766" span={[0.75, 1]} tone={tone(uses('EX'))} />
          <Mux x={562} y={236} h={54} stage="EX" active={uses('EX')} />
          <Mux x={562} y={302} h={54} stage="EX" active={uses('EX')} />
          <path
            d="M 636 230 L 704 262 V 322 L 636 354 V 306 L 652 292 L 636 278 Z"
            strokeLinejoin="round"
            {...partStyle('EX', uses('EX'))}
          />
          <Label x={678} y={297} bold>
            ALU
          </Label>
          {forwarding ? (
            <g data-testid="forwarding-unit" data-active={forwards.length > 0}>
              <Line
                d="M 600 390 H 574 V 358"
                span={[0, 0.5]}
                tone={forwards.length > 0 ? 'forward' : 'idle'}
              />
              <rect
                x={600}
                y={372}
                width={136}
                height={36}
                rx={16}
                fill={
                  forwards.length > 0
                    ? 'color-mix(in srgb, var(--color-primary) 14%, var(--color-surface))'
                    : 'var(--color-surface)'
                }
                stroke="var(--color-primary)"
                strokeWidth={forwards.length > 0 ? 2.5 : 1.5}
              />
              <Label x={668} y={395} color="var(--color-primary)" bold>
                Forwarding unit
              </Label>
            </g>
          ) : null}

          {/* MEM: data memory, and the way around it */}
          <Line
            d="M 784 290 H 826"
            span={isLoad ? [0, 0.5] : [0, 1]}
            tone={tone(isLoad || isStore)}
          />
          <Line d="M 928 290 H 974" span={[0.5, 1]} tone={tone(isLoad)} />
          <Line d="M 802 290 V 380 H 974" tone={tone(skipsMemory)} />
          <rect
            x={828}
            y={232}
            width={100}
            height={116}
            rx={4}
            {...partStyle('MEM', isLoad || isStore)}
          />
          <Label x={878} y={286}>
            Data
          </Label>
          <Label x={878} y={304}>
            memory
          </Label>
          {isLoad || isStore ? (
            <Label x={878} y={334} color={STAGE_COLOR.MEM} bold>
              {isLoad ? 'read' : 'write'}
            </Label>
          ) : null}

          {/* WB: choose the result and write it back to the registers */}
          <Line d="M 992 274 H 1034" span={[0, 0.3]} tone={tone(opcode('WB') === 'lw')} />
          <Line
            d="M 992 306 H 1034"
            span={[0, 0.3]}
            tone={tone(write !== undefined && opcode('WB') !== 'lw')}
          />
          <Line
            d="M 1060 290 H 1090 V 446 H 312 V 318 H 330"
            span={[0.3, 1]}
            tone={tone(write !== undefined)}
          />
          <Mux x={1036} y={252} h={76} stage="WB" active={write !== undefined} />
          <Label
            x={640}
            y={464}
            color={write ? STAGE_COLOR.WB : 'var(--color-subtle)'}
            bold={write !== undefined}
          >
            {write ? `write back x${write.register} = ${toSigned32(write.new)}` : 'write back'}
          </Label>

          {fromWb.length > 0 ? <ForwardLine events={fromWb} /> : null}
          {fromMem.length > 0 ? <ForwardLine events={fromMem} /> : null}
        </svg>
      </div>
      <ul className="text-foreground mt-3 flex flex-wrap gap-x-8 gap-y-2 px-1 text-sm font-medium">
        {LEGEND.map(({ text, color, width }) => (
          <li key={text} className="flex items-center gap-2.5">
            <svg width="44" height="12" aria-hidden>
              <line x1="0" x2="44" y1="6" y2="6" stroke={color} strokeWidth={width} />
            </svg>
            {text}
          </li>
        ))}
        <li className="flex items-center gap-2.5">
          <span
            className="border-danger bg-danger/10 h-4 w-11 rounded border-2 border-dashed"
            aria-hidden
          />
          flush
        </li>
      </ul>
    </RunContext>
  );
});
