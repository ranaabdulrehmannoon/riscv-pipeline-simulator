/** Cycle window for the pipeline diagram. */
export const TIMELINE_WINDOW = 40;

/** A window of at most `size` cycles around `current`, clamped to 1..`last`. */
export function cycleWindow(
  current: number,
  last: number,
  size = TIMELINE_WINDOW,
): [number, number] {
  if (last <= size) return [1, Math.max(last, 1)];
  const start = Math.min(Math.max(1, current - Math.floor(size / 2)), last - size + 1);
  return [start, start + size - 1];
}
