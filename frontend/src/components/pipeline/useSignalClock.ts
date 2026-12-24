/**
 * Moves the signals through the datapath, from the start each time `run` changes.
 *
 * A running CSS animation makes the browser repaint the diagram on every screen refresh. So
 * the animations are kept paused and moved from one clock, 30 times per second. Nothing runs
 * once the signals have arrived.
 */
import { useEffect, type RefObject } from 'react';

const BEAT_MS = 1000 / 30;

function signalAnimations(svg: SVGSVGElement | null): CSSAnimation[] {
  // Not available in every environment (and empty when the user prefers reduced motion).
  if (typeof svg?.getAnimations !== 'function') return [];
  return svg
    .getAnimations({ subtree: true })
    .filter(
      (a): a is CSSAnimation => a instanceof CSSAnimation && a.animationName.startsWith('signal-'),
    );
}

export function useSignalClock(
  diagram: RefObject<SVGSVGElement | null>,
  run: string,
  durationMs: number,
): void {
  useEffect(() => {
    let clock: number | undefined;
    const frame = requestAnimationFrame(() => {
      const animations = signalAnimations(diagram.current);
      if (animations.length === 0) return;
      for (const animation of animations) animation.pause();
      const startedAt = performance.now();
      clock = window.setInterval(() => {
        const elapsed = Math.min(performance.now() - startedAt, durationMs);
        for (const animation of animations) animation.currentTime = elapsed;
        if (elapsed === durationMs) window.clearInterval(clock);
      }, BEAT_MS);
    });
    return () => {
      cancelAnimationFrame(frame);
      window.clearInterval(clock);
    };
  }, [diagram, run, durationMs]);
}
