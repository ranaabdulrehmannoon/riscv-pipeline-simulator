/** The buttons of the datapath: Next, Play, Replay, the explanation, and the playback speed. */
import { Pause, Play, RotateCcw, StepForward } from 'lucide-react';
import type { ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { Select } from '@/components/ui/select';
import { Tooltip } from '@/components/ui/tooltip';
import { useSimulation } from '@/state/hooks';
import { SPEEDS_MS } from '@/state/simulationReducer';

const SPEED_LABELS: Record<(typeof SPEEDS_MS)[number], string> = {
  4000: 'Very slow',
  2500: 'Slow',
  1500: 'Normal',
  700: 'Fast',
};

export function PlayControls({
  onReplay,
  explanation,
}: {
  /** Show the signals of the displayed cycle again. */
  onReplay: () => void;
  explanation: ReactNode;
}) {
  const sim = useSimulation();
  const { session, displayedCycle, isHistory } = sim;
  const { live, playing } = session;
  if (live === null || displayedCycle === null) return null;
  const busy = session.busy !== null;

  // When looking back, Next goes through the cycles that already ran.
  const next = () => (isHistory ? sim.viewCycle(displayedCycle + 1) : sim.stepCycle());

  return (
    <>
      <Tooltip content="Go to the next clock cycle">
        <Button
          variant="primary"
          onClick={() => void next()}
          disabled={busy || playing || (live.finished && !isHistory)}
        >
          <StepForward aria-hidden /> Next
        </Button>
      </Tooltip>
      {playing ? (
        <Button className="w-24" onClick={sim.pause}>
          <Pause aria-hidden /> Pause
        </Button>
      ) : (
        <Tooltip content="Move forward automatically, one cycle after the other">
          <Button className="w-24" onClick={sim.play} disabled={busy || live.finished}>
            <Play aria-hidden /> Play
          </Button>
        </Tooltip>
      )}
      <Tooltip content="Show the signals of this cycle again">
        {/* Before the first cycle there are no signals. */}
        <Button onClick={onReplay} disabled={playing || displayedCycle === 0}>
          <RotateCcw aria-hidden /> Replay
        </Button>
      </Tooltip>
      {explanation}
      <span className="bg-border mx-1 hidden h-6 w-px sm:block" aria-hidden />
      <Select
        label="Playback speed"
        className="w-32"
        value={String(session.speedMs) as `${(typeof SPEEDS_MS)[number]}`}
        options={SPEEDS_MS.map((ms) => ({
          value: String(ms) as `${typeof ms}`,
          label: SPEED_LABELS[ms],
        }))}
        onChange={(value) => {
          sim.setSpeed(Number(value));
        }}
      />
    </>
  );
}
