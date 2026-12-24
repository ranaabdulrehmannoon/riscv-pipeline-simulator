/**
 * Simulation session provider: every control maps to backend requests.
 *
 * - step / step instruction / run / reset / rewind call the engine endpoints;
 * - play repeatedly requests one backend cycle at the chosen speed and pause
 *   stops issuing requests (backend runs are synchronous, see API spec 1.1);
 * - history navigation reads recorded snapshots without changing the engine.
 */
import { useCallback, useEffect, useMemo, useReducer, useRef, type ReactNode } from 'react';

import { ApiError } from '@/api/client';
import type { SimulationState, TimelineResponse } from '@/api/schemas';
import { simulationsApi, type ConfigInput } from '@/api/simulations';
import { cycleWindow } from '@/lib/timeline';

import { SimulationContext, type SimulationContextValue } from './hooks';
import {
  HISTORY_PREFETCH_CYCLES,
  MAX_STEPS_PER_INSTRUCTION,
  displayed,
  initialSession,
  sessionReducer,
  type SessionAction,
} from './simulationReducer';

/** Whether `timeline` holds every instruction of the diagram window around `shown`. */
function timelineCovers(timeline: TimelineResponse | null, shown: number, live: number): boolean {
  if (timeline?.cycle !== live) return false;
  if (timeline.from_cycle === null || timeline.to_cycle === null) return true;
  const [first, last] = cycleWindow(shown, live);
  return timeline.from_cycle <= first && last <= timeline.to_cycle;
}

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  return new ApiError('network', error instanceof Error ? error.message : 'Unexpected error.');
}

export function SimulationProvider({ children }: { children: ReactNode }) {
  const [session, dispatch] = useReducer(sessionReducer, initialSession);
  // `sessionRef` mirrors the reducer state synchronously, so chained actions
  // (e.g. start() followed by runToEnd()) never read a stale session.
  const sessionRef = useRef(session);
  const commit = useCallback((action: SessionAction) => {
    sessionRef.current = sessionReducer(sessionRef.current, action);
    dispatch(action);
  }, []);

  const fail = useCallback(
    (error: unknown) => {
      commit({ type: 'error', error: toApiError(error) });
    },
    [commit],
  );

  // The pipeline diagram only shows a window of cycles around the displayed one, so
  // only that window is fetched: the cost stays constant however long the run is.
  const refreshTimeline = useCallback(
    async (id: string, around?: number) => {
      const current = sessionRef.current;
      const live = current.live?.cycle ?? 0;
      const shown = Math.min(around ?? current.viewCycle ?? live, live);
      const window = live === 0 ? ([0, 0] as const) : cycleWindow(shown, live);
      commit({ type: 'timeline', timeline: await simulationsApi.timeline(id, window) });
    },
    [commit],
  );

  const applyState = useCallback(
    async (state: SimulationState, prune: boolean) => {
      commit({ type: 'state', state, prune });
      await refreshTimeline(state.simulation_id);
    },
    [refreshTimeline, commit],
  );

  const loadHistory = useCallback(
    async (start: number, end: number) => {
      const id = sessionRef.current.simulationId;
      if (id === null || end < start) return;
      let next: number | null = start;
      try {
        while (next !== null && next <= end) {
          const page = await simulationsApi.history(id, next, end);
          commit({ type: 'snapshots', snapshots: page.snapshots });
          next = page.next_start;
        }
      } catch (error) {
        fail(error);
      }
    },
    [fail, commit],
  );

  const withSession = useCallback(
    async (label: string, action: (id: string) => Promise<void>) => {
      const current = sessionRef.current;
      if (current.simulationId === null || current.busy !== null) return;
      commit({ type: 'busy', action: label });
      try {
        await action(current.simulationId);
      } catch (error) {
        fail(error);
        return;
      }
      commit({ type: 'idle' });
    },
    [fail, commit],
  );

  const start = useCallback(
    async (source: string, config: ConfigInput) => {
      const previous = sessionRef.current.simulationId;
      commit({ type: 'busy', action: 'create' });
      try {
        const created = await simulationsApi.create(source, config);
        commit({ type: 'created', created });
        await refreshTimeline(created.simulation_id);
        if (previous !== null) {
          // Free the old session; a failure here does not affect the new one.
          simulationsApi.remove(previous).catch(() => undefined);
        }
        return null;
      } catch (error) {
        const apiError = toApiError(error);
        commit({ type: 'error', error: apiError });
        return apiError;
      }
    },
    [refreshTimeline, commit],
  );

  const stepCycle = useCallback(
    () =>
      withSession('step', async (id) => {
        const response = await simulationsApi.step(id, 1);
        await applyState(response.state, false);
      }),
    [withSession, applyState],
  );

  const stepInstruction = useCallback(
    () =>
      withSession('step-instruction', async (id) => {
        for (let i = 0; i < MAX_STEPS_PER_INSTRUCTION; i += 1) {
          const response = await simulationsApi.step(id, 1);
          commit({ type: 'state', state: response.state, prune: false });
          const retired = response.state.snapshot.events.some((e) => e.type === 'retire');
          if (retired || response.state.finished) break;
        }
        await refreshTimeline(id);
      }),
    [withSession, refreshTimeline, commit],
  );

  const runToEnd = useCallback(
    () =>
      withSession('run', async (id) => {
        const before = sessionRef.current.live?.cycle ?? 0;
        const response = await simulationsApi.run(id);
        await applyState(response.state, false);
        const last = response.state.cycle;
        await loadHistory(Math.max(before + 1, last - HISTORY_PREFETCH_CYCLES + 1), last - 1);
      }),
    [withSession, applyState, loadHistory],
  );

  const reset = useCallback(
    () =>
      withSession('reset', async (id) => {
        commit({ type: 'pause' });
        await applyState(await simulationsApi.reset(id), true);
      }),
    [withSession, applyState, commit],
  );

  const rewind = useCallback(
    () =>
      withSession('rewind', async (id) => {
        commit({ type: 'pause' });
        const { viewCycle } = sessionRef.current;
        const target = viewCycle !== null ? { cycle: viewCycle } : { steps: 1 };
        const state = await simulationsApi.rewind(id, target);
        commit({ type: 'view', cycle: null });
        await applyState(state, true);
      }),
    [withSession, applyState, commit],
  );

  const viewCycle = useCallback(
    async (cycle: number | null) => {
      const current = sessionRef.current;
      if (current.simulationId === null || current.live === null) return;
      const id = current.simulationId;
      try {
        if (cycle !== null && cycle < current.live.cycle && !(cycle in current.snapshots)) {
          const snapshot = await simulationsApi.historyCycle(id, cycle);
          commit({ type: 'snapshots', snapshots: [snapshot] });
        }
        commit({ type: 'view', cycle });
        const shown = cycle === null ? current.live.cycle : Math.min(cycle, current.live.cycle);
        if (!timelineCovers(sessionRef.current.timeline, shown, current.live.cycle)) {
          await refreshTimeline(id, shown);
        }
      } catch (error) {
        fail(error);
      }
    },
    [fail, commit, refreshTimeline],
  );

  const close = useCallback(async () => {
    const id = sessionRef.current.simulationId;
    commit({ type: 'closed' });
    if (id !== null) await simulationsApi.remove(id).catch(() => undefined);
  }, [commit]);

  // Playback: one backend step per tick while playing.
  useEffect(() => {
    if (!session.playing) return undefined;
    const timer = window.setInterval(() => {
      const current = sessionRef.current;
      if (current.busy === null && current.live && !current.live.finished) {
        void stepCycle();
      }
    }, session.speedMs);
    return () => {
      window.clearInterval(timer);
    };
  }, [session.playing, session.speedMs, stepCycle]);

  const value = useMemo<SimulationContextValue>(() => {
    const view = displayed(session);
    return {
      session,
      displayedCycle: view.cycle,
      displayedSnapshot: view.snapshot,
      isHistory: view.isHistory,
      start,
      stepCycle,
      stepInstruction,
      runToEnd,
      play: () => {
        commit({ type: 'play' });
        // Move at once; the following cycles come at the chosen speed.
        void stepCycle();
      },
      pause: () => {
        commit({ type: 'pause' });
      },
      reset,
      rewind,
      viewCycle,
      setSpeed: (speedMs) => {
        commit({ type: 'speed', speedMs });
      },
      clearError: () => {
        commit({ type: 'clear-error' });
      },
      close,
    };
  }, [
    commit,
    session,
    start,
    stepCycle,
    stepInstruction,
    runToEnd,
    reset,
    rewind,
    viewCycle,
    close,
  ]);

  return <SimulationContext.Provider value={value}>{children}</SimulationContext.Provider>;
}
