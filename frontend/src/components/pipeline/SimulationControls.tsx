/** Jump, rewind and look back. Every button asks the backend. */
import {
  ChevronLeft,
  ChevronRight,
  FastForward,
  Radio,
  RotateCcw,
  SkipForward,
  Undo2,
} from 'lucide-react';

import { SessionStatusBadge } from '@/components/common/StatusBadge';
import { Button } from '@/components/ui/button';
import { Slider } from '@/components/ui/slider';
import { Tooltip } from '@/components/ui/tooltip';
import { useSimulation } from '@/state/hooks';

export function SimulationControls() {
  const sim = useSimulation();
  const { session, displayedCycle, isHistory } = sim;
  const live = session.live;
  if (live === null || displayedCycle === null) return null;

  const busy = session.busy !== null;
  const finished = live.finished;
  const lastCycle = live.cycle;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Tooltip content="Go on until the next instruction is finished">
          <Button
            onClick={() => void sim.stepInstruction()}
            disabled={finished || busy || session.playing}
          >
            <SkipForward aria-hidden /> Step instruction
          </Button>
        </Tooltip>
        <Tooltip content="Go to the end of the program">
          <Button
            onClick={() => void sim.runToEnd()}
            disabled={finished || busy || session.playing}
          >
            <FastForward aria-hidden /> Run to end
          </Button>
        </Tooltip>
        <Tooltip
          content={
            isHistory
              ? `Go back to cycle ${displayedCycle} and continue from there`
              : 'Go back one cycle'
          }
        >
          <Button onClick={() => void sim.rewind()} disabled={busy || lastCycle === 0}>
            <Undo2 aria-hidden /> {isHistory ? `Rewind to ${displayedCycle}` : 'Rewind'}
          </Button>
        </Tooltip>
        <Button variant="ghost" onClick={() => void sim.reset()} disabled={busy || lastCycle === 0}>
          <RotateCcw aria-hidden /> Reset
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button
          size="icon"
          variant="ghost"
          aria-label="Previous cycle"
          disabled={displayedCycle === 0 || session.playing}
          onClick={() => void sim.viewCycle(displayedCycle - 1)}
        >
          <ChevronLeft />
        </Button>
        <Slider
          label="Cycle"
          className="min-w-40 flex-1"
          min={0}
          max={lastCycle}
          value={displayedCycle}
          disabled={lastCycle === 0 || session.playing}
          onChange={(value) => void sim.viewCycle(value)}
        />
        <Button
          size="icon"
          variant="ghost"
          aria-label="Next cycle"
          disabled={!isHistory || session.playing}
          onClick={() => void sim.viewCycle(displayedCycle + 1)}
        >
          <ChevronRight />
        </Button>
        <p className="text-foreground min-w-32 font-mono text-sm" aria-live="polite">
          cycle <span className="text-primary">{displayedCycle}</span> / {lastCycle}
        </p>
        {isHistory ? (
          <Button size="sm" variant="secondary" onClick={() => void sim.viewCycle(null)}>
            <Radio aria-hidden /> Back to latest cycle
          </Button>
        ) : null}
        <SessionStatusBadge status={live.status} />
        {session.busy ? (
          <span className="text-muted text-xs" role="status">
            Working…
          </span>
        ) : null}
      </div>
    </div>
  );
}
