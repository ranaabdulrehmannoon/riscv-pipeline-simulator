/**
 * Progress of the signals through the datapath in the displayed cycle: it moves them, and can
 * hold them, drag them back and forth or show them again.
 *
 * A running CSS animation makes the browser repaint the diagram on every screen refresh. So
 * the animations are kept paused and moved from one clock, 30 times per second. The position
 * is written straight to the DOM, and nothing runs once the signals have arrived.
 */
import { Pause, Play, RotateCcw } from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';

import { Button } from '@/components/ui/button';

type Status = 'running' | 'held' | 'done' | 'none';

const ACTION = {
  running: { label: 'Hold signals', icon: Pause },
  held: { label: 'Continue signals', icon: Play },
  done: { label: 'Show signals again', icon: RotateCcw },
  none: { label: 'Show signals again', icon: RotateCcw },
} as const;

function signalAnimations(svg: SVGSVGElement | null): CSSAnimation[] {
  // Not available in every environment (and empty when the user prefers reduced motion).
  if (typeof svg?.getAnimations !== 'function') return [];
  return svg
    .getAnimations({ subtree: true })
    .filter(
      (a): a is CSSAnimation => a instanceof CSSAnimation && a.animationName.startsWith('signal-'),
    );
}

const BEAT_MS = 1000 / 30;

export function SignalProgress({
  diagram,
  cycle,
  durationMs,
}: {
  diagram: RefObject<SVGSVGElement | null>;
  cycle: number;
  durationMs: number;
}) {
  const [status, setStatus] = useState<Status>('running');
  const slider = useRef<HTMLInputElement>(null);
  const percent = useRef<HTMLSpanElement>(null);
  const animations = useRef<CSSAnimation[]>([]);
  const position = useRef(0);
  const clock = useRef<number | undefined>(undefined);

  const moveTo = useCallback(
    (ms: number) => {
      position.current = ms;
      for (const animation of animations.current) animation.currentTime = ms;
      const value = Math.round((ms / durationMs) * 100);
      if (slider.current) slider.current.value = String(value);
      if (percent.current) percent.current.textContent = `${String(value)}%`;
    },
    [durationMs],
  );

  const run = useCallback(
    (from: number) => {
      const startedAt = performance.now() - from;
      window.clearInterval(clock.current);
      clock.current = window.setInterval(() => {
        const elapsed = performance.now() - startedAt;
        moveTo(Math.min(elapsed, durationMs));
        if (elapsed < durationMs) return;
        window.clearInterval(clock.current);
        setStatus('done');
      }, BEAT_MS);
    },
    [durationMs, moveTo],
  );

  // Every cycle draws new lines, with new animations.
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      animations.current = signalAnimations(diagram.current);
      for (const animation of animations.current) animation.pause();
      if (animations.current.length === 0) {
        moveTo(durationMs);
        setStatus('none');
        return;
      }
      setStatus('running');
      run(0);
    });
    return () => {
      cancelAnimationFrame(frame);
      window.clearInterval(clock.current);
    };
  }, [cycle, diagram, durationMs, moveTo, run]);

  const hold = () => {
    window.clearInterval(clock.current);
    setStatus('held');
  };

  const { label, icon: Icon } = ACTION[status];
  const none = status === 'none';
  return (
    <div className="border-border bg-surface-raised mt-3 flex items-center gap-3 rounded-lg border px-3 py-2">
      <Button
        size="icon"
        aria-label={label}
        title={label}
        disabled={none}
        onClick={() => {
          if (status === 'running') hold();
          else {
            setStatus('running');
            run(position.current < durationMs ? position.current : 0);
          }
        }}
      >
        <Icon aria-hidden />
      </Button>
      <span className="text-foreground hidden text-sm font-medium whitespace-nowrap sm:inline">
        Signal progress
      </span>
      <input
        ref={slider}
        type="range"
        min={0}
        max={100}
        defaultValue={0}
        disabled={none}
        aria-label="Signal progress in this cycle"
        className="accent-primary h-5 min-w-0 flex-1 cursor-pointer disabled:cursor-default disabled:opacity-50"
        onChange={(event) => {
          hold();
          moveTo((event.currentTarget.valueAsNumber / 100) * durationMs);
        }}
      />
      <span ref={percent} className="text-muted w-11 text-right font-mono text-sm">
        0%
      </span>
    </div>
  );
}
