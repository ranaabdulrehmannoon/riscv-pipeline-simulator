/**
 * The results shown on the screens: names, meanings, and how the clock cycles
 * add up. Every number comes from the backend; this module only names them.
 */
import type { Metrics } from '@/api/schemas';

import { formatNumber, formatPercent } from './format';

/** Extra cycles for the first instruction to pass a five-stage pipeline (5 - 1). */
export const FILL_CYCLES = 4;

export interface MetricDefinition {
  key: keyof Metrics;
  label: string;
  definition: string;
  format: (metrics: Metrics) => string;
}

const int = (key: keyof Metrics) => (m: Metrics) => String(m[key]);

export const METRIC_GROUPS: readonly { title: string; metrics: readonly MetricDefinition[] }[] = [
  {
    title: 'Speed',
    metrics: [
      {
        key: 'total_cycles',
        label: 'Clock cycles',
        definition: 'How many cycles the program needed.',
        format: int('total_cycles'),
      },
      {
        key: 'retired_instructions',
        label: 'Instructions finished',
        definition: 'Instructions that completed WB. A nop is not counted.',
        format: int('retired_instructions'),
      },
      {
        key: 'cpi',
        label: 'CPI',
        definition: 'Cycles per instruction = clock cycles ÷ instructions. Lower is better.',
        format: (m) => formatNumber(m.cpi),
      },
    ],
  },
  {
    title: 'Branch prediction',
    metrics: [
      {
        key: 'branch_count',
        label: 'Branches',
        definition: 'How many times a branch was checked.',
        format: int('branch_count'),
      },
      {
        key: 'correct_predictions',
        label: 'Correct predictions',
        definition: 'The predictor guessed right.',
        format: int('correct_predictions'),
      },
      {
        key: 'incorrect_predictions',
        label: 'Wrong predictions',
        definition: 'The predictor guessed wrong.',
        format: int('incorrect_predictions'),
      },
      {
        key: 'prediction_accuracy',
        label: 'Accuracy',
        definition: 'Correct predictions ÷ all branches.',
        format: (m) => formatPercent(m.prediction_accuracy),
      },
    ],
  },
  {
    title: 'Lost cycles',
    metrics: [
      {
        key: 'data_hazard_stalls',
        label: 'Stall cycles',
        definition: 'An instruction waited in ID because of a data hazard.',
        format: int('data_hazard_stalls'),
      },
      {
        key: 'control_hazard_stalls',
        label: 'Flush cycles',
        definition: 'Cycles lost because of wrong predictions (recovery penalty).',
        format: int('control_hazard_stalls'),
      },
      {
        key: 'wrong_path_instructions_squashed',
        label: 'Flushed instructions',
        definition: 'Wrong-path (ghost) instructions that were removed.',
        format: int('wrong_path_instructions_squashed'),
      },
    ],
  },
  {
    title: 'Forwarding',
    metrics: [
      {
        key: 'forwards_ex_mem_to_ex',
        label: 'Forward from MEM to EX',
        definition: 'The value came from the instruction just before.',
        format: int('forwards_ex_mem_to_ex'),
      },
      {
        key: 'forwards_mem_wb_to_ex',
        label: 'Forward from WB to EX',
        definition: 'The value came from two instructions before, or from a load.',
        format: int('forwards_mem_wb_to_ex'),
      },
    ],
  },
];

export interface CycleSegment {
  key: 'retired' | 'fill' | 'data' | 'control';
  label: string;
  cycles: number;
}

/**
 * Split the clock cycles into instructions + 4 + stall cycles + flush cycles.
 * `balanced` is false when the parts do not add up, e.g. for a run that is
 * not finished yet.
 */
export function cycleBreakdown(metrics: Metrics): { segments: CycleSegment[]; balanced: boolean } {
  const fill = metrics.retired_instructions > 0 ? FILL_CYCLES : 0;
  const segments: CycleSegment[] = [
    { key: 'retired', label: 'Instructions', cycles: metrics.retired_instructions },
    { key: 'fill', label: 'Filling the pipeline', cycles: fill },
    { key: 'data', label: 'Stall cycles', cycles: metrics.data_hazard_stalls },
    { key: 'control', label: 'Flush cycles', cycles: metrics.control_hazard_stalls },
  ];
  const sum = segments.reduce((total, s) => total + s.cycles, 0);
  return { segments, balanced: !metrics.partial && sum === metrics.total_cycles };
}
