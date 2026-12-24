/** Analytics helpers, checked against metrics and events recorded from the real backend. */
import { describe, expect, it } from 'vitest';

import type { CompareResult, Snapshot } from '@/api/schemas';
import { fixtures } from '@/test/fakeBackend';

import { explainCycle } from './explanations';
import { comparisonInsights } from './insights';
import { FILL_CYCLES, METRIC_GROUPS, cycleBreakdown } from './metrics';

const finalMetrics = fixtures.steps[fixtures.steps.length - 1]!.state.metrics;
const at = (cycle: number): Snapshot => fixtures.history.snapshots[cycle]!;
const texts = new Map(fixtures.timeline.instructions.map((i) => [i.seq, i.text]));

describe('cycleBreakdown', () => {
  it('splits a halted run into instructions, 4, stall and flush cycles that add up', () => {
    const { segments, balanced } = cycleBreakdown(finalMetrics);

    expect(balanced).toBe(true);
    expect(segments.map((s) => s.cycles)).toEqual([
      finalMetrics.retired_instructions,
      FILL_CYCLES,
      finalMetrics.data_hazard_stalls,
      finalMetrics.control_hazard_stalls,
    ]);
    expect(segments.reduce((sum, s) => sum + s.cycles, 0)).toBe(finalMetrics.total_cycles);
  });

  it('does not claim balance for an unfinished run', () => {
    expect(cycleBreakdown(fixtures.steps[5]!.state.metrics).balanced).toBe(false);
  });

  it('defines every metric the analytics page shows', () => {
    const keys = METRIC_GROUPS.flatMap((g) => g.metrics.map((m) => m.key));
    for (const required of [
      'total_cycles',
      'retired_instructions',
      'cpi',
      'prediction_accuracy',
      'branch_count',
      'correct_predictions',
      'incorrect_predictions',
      'data_hazard_stalls',
      'control_hazard_stalls',
      'wrong_path_instructions_squashed',
    ] as const) {
      expect(keys).toContain(required);
    }
  });
});

describe('comparisonInsights', () => {
  const results = fixtures.compare.results;

  it('names the fastest configuration with its measured cycles and CPI', () => {
    const best = [...results].sort((a, b) => a.total_cycles - b.total_cycles)[0]!;
    const insights = comparisonInsights(results);

    const fastest = insights.find((i) => i.tone === 'success');
    expect(fastest?.text).toContain(`"${best.label}" is the fastest: ${best.total_cycles} cycles`);
  });

  it('attributes the cycle difference to measured stall differences', () => {
    const sorted = [...results].sort((a, b) => a.total_cycles - b.total_cycles);
    const best = sorted[0]!;
    const worst = sorted[sorted.length - 1]!;
    const text = comparisonInsights(results)
      .map((i) => i.text)
      .join('\n');

    expect(text).toContain(
      `Flush cycles: ${best.metrics.control_hazard_stalls} for "${best.label}" and ${worst.metrics.control_hazard_stalls} for "${worst.label}"`,
    );
  });

  it('explains forwarding when only forwarding differs', () => {
    const base = results[0]!;
    const on: CompareResult = {
      ...base,
      label: 'Forwarding on',
      total_cycles: 10,
      config: { ...base.config, forwarding: true },
      metrics: { ...base.metrics, data_hazard_stalls: 0, control_hazard_stalls: 0, cpi: 1.25 },
    };
    const off: CompareResult = {
      ...base,
      label: 'Forwarding off',
      total_cycles: 14,
      config: { ...base.config, forwarding: false },
      metrics: { ...base.metrics, data_hazard_stalls: 4, control_hazard_stalls: 0, cpi: 1.75 },
    };

    const text = comparisonInsights([on, off])
      .map((i) => i.text)
      .join('\n');

    expect(text).toContain('Without forwarding, an instruction must wait in ID');
    expect(text).toContain('Stall cycles: 0 for "Forwarding on" and 4 for "Forwarding off"');
  });

  it('reports equal results and needs at least two runs', () => {
    const one = results[0]!;
    expect(comparisonInsights([one])).toEqual([]);
    expect(
      comparisonInsights([one, { ...one, label: 'copy' }]).some((i) =>
        i.text.includes('makes no difference'),
      ),
    ).toBe(true);
  });
});

describe('explainCycle', () => {
  it('answers why an instruction is waiting during a stall', () => {
    const questions = explainCycle(at(4), texts);
    const stall = at(4).events.find((e) => e.type === 'stall');

    const waiting = questions.find((q) => q.topic === 'stall');
    expect(waiting?.question).toMatch(/^Why is ".+" waiting\?$/);
    expect(waiting?.answers).toEqual([stall?.explanation]);
    expect(
      questions.some((q) => q.topic === 'hazard' && q.answers.includes(stall?.explanation ?? '')),
    ).toBe(false);
  });

  it('answers where a forwarded value comes from', () => {
    const forward = at(6).events.find((e) => e.type === 'forward');
    if (forward?.type !== 'forward') throw new Error('cycle 6 forwards');

    const question = explainCycle(at(6), texts).find((q) => q.topic === 'forward');

    expect(question?.question).toContain(`get x${forward.register} from?`);
    expect(question?.answers[0]).toContain('Forward from');
    expect(new Set(question?.answers).size).toBe(question?.answers.length);
  });

  it('explains a misprediction and the flush', () => {
    const questions = explainCycle(at(8), texts);

    expect(questions.find((q) => q.topic === 'outcome')?.question).toMatch(
      /^Was the prediction for ".+" correct\?$/,
    );
    expect(questions.find((q) => q.topic === 'outcome')?.answers[0]).toContain('WRONG');
    expect(questions.find((q) => q.topic === 'flush')?.question).toBe('What is flushed?');
  });

  it('has nothing to explain in an empty pipeline', () => {
    expect(explainCycle(at(0), texts)).toEqual([]);
  });
});
