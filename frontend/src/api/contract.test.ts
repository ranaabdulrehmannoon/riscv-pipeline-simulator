/**
 * Contract test: every response recorded from the real backend must satisfy
 * the frontend schemas. Regenerate the fixtures after backend API changes.
 */
import { describe, expect, it, vi } from 'vitest';

import { fixtures } from '@/test/fakeBackend';

import { ApiError } from './client';
import {
  compareResponse,
  executionResponse,
  historyResponse,
  simulationCreated,
  simulationState,
  timelineResponse,
  validateResponse,
} from './schemas';
import { simulationsApi } from './simulations';

describe('backend contract', () => {
  it('accepts every recorded response', () => {
    expect(simulationCreated.parse(fixtures.created).state.cycle).toBe(0);
    fixtures.steps.forEach((step, index) => {
      expect(executionResponse.parse(step).state.cycle).toBe(index + 1);
    });
    expect(historyResponse.parse(fixtures.history).snapshots).toHaveLength(17);
    expect(timelineResponse.parse(fixtures.timeline).ghosts.length).toBeGreaterThan(0);
    expect(simulationState.parse(fixtures.rewound).cycle).toBe(15);
    expect(simulationState.parse(fixtures.reset).cycle).toBe(0);
    expect(validateResponse.parse(fixtures.validateOk).valid).toBe(true);
    expect(validateResponse.parse(fixtures.validateError).valid).toBe(false);
    expect(compareResponse.parse(fixtures.compare).results).toHaveLength(4);
  });

  it('covers every event type the UI renders', () => {
    const types = new Set(fixtures.history.snapshots.flatMap((s) => s.events.map((e) => e.type)));
    for (const type of [
      'fetch',
      'hazard',
      'stall',
      'forward',
      'branch_predicted',
      'branch_resolved',
      'flush',
      'register_write',
      'memory_read',
      'memory_write',
      'retire',
      'halt',
    ]) {
      expect(types).toContain(type);
    }
  });

  it('rejects a response that breaks the contract', async () => {
    const broken = { ...fixtures.created, state: { ...fixtures.created.state, cycle: 'zero' } };
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response(JSON.stringify(broken), { status: 201 })),
    );

    await expect(simulationsApi.create('x', {})).rejects.toMatchObject({
      kind: 'invalid-response',
    });
  });

  it('decodes the backend error envelope including diagnostics', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(new Response(JSON.stringify(fixtures.assemblyError), { status: 422 })),
    );

    const error = await simulationsApi.create('add x1, x2', {}).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: 'assembly_error', status: 422 });
    expect((error as ApiError).diagnostics.map((d) => d.code)).toEqual([
      'operand_count',
      'unknown_mnemonic',
    ]);
  });
});
