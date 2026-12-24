import { describe, expect, it } from 'vitest';

import { ApiError } from '@/api/client';
import { fixtures } from '@/test/fakeBackend';

import {
  displayed,
  initialSession,
  sessionReducer,
  type SimulationSession,
} from './simulationReducer';

function created(): SimulationSession {
  return sessionReducer(initialSession, { type: 'created', created: fixtures.created });
}

function stepTo(session: SimulationSession, cycle: number): SimulationSession {
  let next = session;
  for (let c = 1; c <= cycle; c += 1) {
    next = sessionReducer(next, {
      type: 'state',
      state: fixtures.steps[c - 1]!.state,
      prune: false,
    });
  }
  return next;
}

describe('sessionReducer', () => {
  it('stores the created session with snapshot 0 cached', () => {
    const session = created();

    expect(session.simulationId).toBe(fixtures.created.simulation_id);
    expect(Object.keys(session.snapshots)).toEqual(['0']);
    expect(displayed(session)).toMatchObject({ cycle: 0, isHistory: false });
  });

  it('caches every executed cycle', () => {
    const session = stepTo(created(), 5);

    expect(Object.keys(session.snapshots).map(Number)).toEqual([0, 1, 2, 3, 4, 5]);
    expect(session.live?.cycle).toBe(5);
  });

  it('prunes cached cycles after a rewind or reset', () => {
    const session = sessionReducer(stepTo(created(), 6), {
      type: 'state',
      state: fixtures.steps[2]!.state,
      prune: true,
    });

    expect(Object.keys(session.snapshots).map(Number)).toEqual([0, 1, 2, 3]);
  });

  it('shows a cached history cycle and returns to live past the end', () => {
    let session = sessionReducer(stepTo(created(), 6), { type: 'view', cycle: 2 });
    expect(displayed(session)).toMatchObject({ cycle: 2, isHistory: true });
    expect(displayed(session).snapshot?.cycle).toBe(2);

    session = sessionReducer(session, { type: 'view', cycle: 99 });
    expect(displayed(session)).toMatchObject({ cycle: 6, isHistory: false });
  });

  it('only plays an unfinished simulation and stops playing when it finishes or fails', () => {
    let session = sessionReducer(created(), { type: 'play' });
    expect(session.playing).toBe(true);

    session = sessionReducer(session, {
      type: 'state',
      state: fixtures.steps[fixtures.steps.length - 1]!.state,
      prune: false,
    });
    expect(session.playing).toBe(false);
    expect(sessionReducer(session, { type: 'play' }).playing).toBe(false);

    const failing = sessionReducer(sessionReducer(created(), { type: 'play' }), {
      type: 'error',
      error: new ApiError('network', 'down'),
    });
    expect(failing.playing).toBe(false);
    expect(failing.error?.message).toBe('down');
  });

  it('keeps the chosen speed across new sessions', () => {
    const fast = sessionReducer(initialSession, { type: 'speed', speedMs: 700 });

    expect(sessionReducer(fast, { type: 'created', created: fixtures.created }).speedMs).toBe(700);
    expect(sessionReducer(fast, { type: 'closed' }).speedMs).toBe(700);
  });
});
