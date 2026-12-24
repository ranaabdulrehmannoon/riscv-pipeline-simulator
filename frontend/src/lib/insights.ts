/**
 * "Why are the results different?" — short sentences made only from the
 * numbers the backend measured for each run. Nothing is estimated.
 */
import type { CompareResult } from '@/api/schemas';

import { formatNumber, formatPercent } from './format';

export interface Insight {
  tone: 'info' | 'warning' | 'success';
  text: string;
}

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? '' : 's'}`;

export function comparisonInsights(results: readonly CompareResult[]): Insight[] {
  if (results.length < 2) return [];
  const insights: Insight[] = [];
  if (results.some((r) => r.status !== 'halted')) {
    insights.push({
      tone: 'warning',
      text: 'Some runs did not finish, so their numbers cannot be compared fairly.',
    });
  }
  if (results.some((r) => r.reference_match === false)) {
    insights.push({
      tone: 'warning',
      text: 'The final registers or memory of a run are not correct. Please report this problem.',
    });
  }

  const sorted = [...results].sort((a, b) => a.total_cycles - b.total_cycles);
  const best = sorted[0];
  const worst = sorted[sorted.length - 1];
  if (best === undefined || worst === undefined) return insights;

  if (best.total_cycles === worst.total_cycles) {
    insights.push({
      tone: 'info',
      text: `All runs took ${plural(best.total_cycles, 'cycle')}. For this program the setting makes no difference.`,
    });
    return insights;
  }

  const saved = worst.total_cycles - best.total_cycles;
  insights.push({
    tone: 'success',
    text: `"${best.label}" is the fastest: ${plural(best.total_cycles, 'cycle')} (CPI ${formatNumber(best.metrics.cpi)}). "${worst.label}" needs ${plural(worst.total_cycles, 'cycle')} (CPI ${formatNumber(worst.metrics.cpi)}), which is ${saved} more.`,
  });

  const stalls = [best.metrics.data_hazard_stalls, worst.metrics.data_hazard_stalls] as const;
  if (stalls[0] !== stalls[1]) {
    const noForwarding = best.config.forwarding && !worst.config.forwarding;
    insights.push({
      tone: 'info',
      text:
        `Stall cycles: ${stalls[0]} for "${best.label}" and ${stalls[1]} for "${worst.label}".` +
        (noForwarding
          ? ' Without forwarding, an instruction must wait in ID until the value it needs is written in WB.'
          : ''),
    });
  }

  const flushes = [
    best.metrics.control_hazard_stalls,
    worst.metrics.control_hazard_stalls,
  ] as const;
  if (flushes[0] !== flushes[1]) {
    insights.push({
      tone: 'info',
      text: `Flush cycles: ${flushes[0]} for "${best.label}" and ${flushes[1]} for "${worst.label}". Every wrong prediction can cost 2 cycles, because the instructions in IF and ID are removed.`,
    });
    const byAccuracy = [...results].sort(
      (a, b) => (b.metrics.prediction_accuracy ?? 0) - (a.metrics.prediction_accuracy ?? 0),
    );
    const top = byAccuracy[0];
    const bottom = byAccuracy[byAccuracy.length - 1];
    if (top && bottom && top.metrics.correct_predictions !== bottom.metrics.correct_predictions) {
      insights.push({
        tone: 'info',
        text: `"${top.label}" guessed ${top.metrics.correct_predictions} of ${top.metrics.branch_count} branches correctly (${formatPercent(top.metrics.prediction_accuracy)}). "${bottom.label}" guessed ${bottom.metrics.correct_predictions} (${formatPercent(bottom.metrics.prediction_accuracy)}).`,
      });
    }
  }
  return insights;
}
