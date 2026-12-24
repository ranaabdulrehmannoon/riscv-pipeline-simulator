/**
 * Pure state transitions for the active simulation session.
 *
 * The reducer only stores what the backend returned. It never derives a
 * processor state: `snapshots` is a cache of backend snapshots keyed by cycle,
 * and the displayed cycle is either the live engine cycle or a cached one.
 */
import type { ApiError } from '@/api/client';
import type {
  Program,
  SimulationCreated,
  SimulationState,
  Snapshot,
  TimelineResponse,
} from '@/api/schemas';

export interface SimulationSession {
  simulationId: string | null;
  program: Program | null;
  live: SimulationState | null;
  snapshots: Readonly<Record<number, Snapshot>>;
  timeline: TimelineResponse | null;
  /** Cycle being inspected from history; `null` follows the live engine cycle. */
  viewCycle: number | null;
  busy: string | null;
  error: ApiError | null;
  playing: boolean;
  speedMs: number;
}

export const SPEEDS_MS = [4000, 2500, 1500, 700] as const;
/** Step-instruction safety bound: no instruction takes longer than this to retire. */
export const MAX_STEPS_PER_INSTRUCTION = 64;
/** After a long run, recent history is prefetched so the event log is populated. */
export const HISTORY_PREFETCH_CYCLES = 500;

export const initialSession: SimulationSession = {
  simulationId: null,
  program: null,
  live: null,
  snapshots: {},
  timeline: null,
  viewCycle: null,
  busy: null,
  error: null,
  playing: false,
  speedMs: 4000,
};

export type SessionAction =
  | { type: 'busy'; action: string }
  | { type: 'created'; created: SimulationCreated }
  | { type: 'state'; state: SimulationState; prune: boolean }
  | { type: 'snapshots'; snapshots: Snapshot[] }
  | { type: 'timeline'; timeline: TimelineResponse }
  | { type: 'view'; cycle: number | null }
  | { type: 'error'; error: ApiError }
  | { type: 'clear-error' }
  | { type: 'idle' }
  | { type: 'play' }
  | { type: 'pause' }
  | { type: 'speed'; speedMs: number }
  | { type: 'closed' };

export function sessionReducer(
  session: SimulationSession,
  action: SessionAction,
): SimulationSession {
  switch (action.type) {
    case 'busy':
      return { ...session, busy: action.action, error: null };
    case 'created':
      return {
        ...initialSession,
        speedMs: session.speedMs,
        simulationId: action.created.simulation_id,
        program: action.created.program,
        live: action.created.state,
        snapshots: { [action.created.state.cycle]: action.created.state.snapshot },
      };
    case 'state': {
      const { state } = action;
      const snapshots: Record<number, Snapshot> = action.prune
        ? Object.fromEntries(
            Object.entries(session.snapshots).filter(([cycle]) => Number(cycle) <= state.cycle),
          )
        : { ...session.snapshots };
      snapshots[state.cycle] = state.snapshot;
      const viewCycle =
        session.viewCycle !== null && session.viewCycle <= state.cycle ? session.viewCycle : null;
      return {
        ...session,
        live: state,
        snapshots,
        viewCycle,
        busy: null,
        playing: session.playing && !state.finished,
      };
    }
    case 'snapshots': {
      const snapshots: Record<number, Snapshot> = { ...session.snapshots };
      for (const snapshot of action.snapshots) snapshots[snapshot.cycle] = snapshot;
      return { ...session, snapshots };
    }
    case 'timeline':
      return { ...session, timeline: action.timeline };
    case 'view': {
      const last = session.live?.cycle ?? 0;
      const cycle =
        action.cycle === null || action.cycle >= last ? null : Math.max(0, action.cycle);
      return { ...session, viewCycle: cycle, busy: null };
    }
    case 'error':
      return { ...session, error: action.error, busy: null, playing: false };
    case 'clear-error':
      return { ...session, error: null };
    case 'idle':
      return { ...session, busy: null };
    case 'play':
      return session.live && !session.live.finished
        ? { ...session, playing: true, viewCycle: null }
        : session;
    case 'pause':
      return { ...session, playing: false };
    case 'speed':
      return { ...session, speedMs: action.speedMs };
    case 'closed':
      return { ...initialSession, speedMs: session.speedMs };
  }
}

/** The cycle shown in the UI and its snapshot (if it has been fetched). */
export function displayed(session: SimulationSession): {
  cycle: number | null;
  snapshot: Snapshot | null;
  isHistory: boolean;
} {
  if (session.live === null) return { cycle: null, snapshot: null, isHistory: false };
  if (session.viewCycle === null) {
    return { cycle: session.live.cycle, snapshot: session.live.snapshot, isHistory: false };
  }
  return {
    cycle: session.viewCycle,
    snapshot: session.snapshots[session.viewCycle] ?? null,
    isHistory: true,
  };
}
