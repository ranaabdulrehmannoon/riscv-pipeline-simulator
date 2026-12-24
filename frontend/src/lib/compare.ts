/**
 * Comparison presets: the workspace configuration with exactly one setting
 * changed. The program and the start values are the same in every run.
 */
import type { PredictorName } from '@/api/schemas';
import type { ConfigInput } from '@/api/simulations';
import { PREDICTOR_LABEL } from '@/lib/config';
import { toConfigInput, type WorkspaceConfig } from '@/state/workspaceModel';

export type Preset = 'forwarding' | 'static' | 'dynamic' | 'predictors';

export const PRESETS: readonly { value: Preset; label: string }[] = [
  { value: 'forwarding', label: 'A · Forwarding on vs off' },
  { value: 'static', label: 'B · Always Taken vs Always Not Taken' },
  { value: 'dynamic', label: 'C · 1-bit vs 2-bit predictor' },
  { value: 'predictors', label: 'D · All four branch predictors' },
];

function predictorRuns(base: ConfigInput, predictors: readonly PredictorName[]) {
  return predictors.map((predictor) => ({
    label: PREDICTOR_LABEL[predictor],
    config: { ...base, predictor },
  }));
}

/** The configurations a preset runs. */
export function presetConfigs(
  preset: Preset,
  base: WorkspaceConfig,
): { label: string; config: ConfigInput }[] {
  const common = toConfigInput(base);
  switch (preset) {
    case 'forwarding':
      return [true, false].map((forwarding) => ({
        label: forwarding ? 'Forwarding on' : 'Forwarding off',
        config: { ...common, forwarding },
      }));
    case 'static':
      return predictorRuns(common, ['always_taken', 'always_not_taken']);
    case 'dynamic':
      return predictorRuns(common, ['one_bit', 'two_bit']);
    case 'predictors':
      return predictorRuns(common, ['always_taken', 'always_not_taken', 'one_bit', 'two_bit']);
  }
}
