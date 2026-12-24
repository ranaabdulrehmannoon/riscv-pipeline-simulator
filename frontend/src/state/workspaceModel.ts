/** Workspace data model: the program being edited and its simulation configuration. */
import type { PredictorName } from '@/api/schemas';
import type { ConfigInput } from '@/api/simulations';
import { DEFAULT_EXAMPLE, type ExampleProgram } from '@/lib/examples';

export interface WorkspaceConfig {
  forwarding: boolean;
  predictor: PredictorName;
  initial_registers: Record<string, number>;
  initial_memory: Record<string, number>;
}

export interface Workspace {
  source: string;
  config: WorkspaceConfig;
  exampleId: string | null;
}

export const DEFAULT_CONFIG: WorkspaceConfig = {
  forwarding: true,
  predictor: 'two_bit',
  initial_registers: {},
  initial_memory: {},
};

export const WORKSPACE_STORAGE_KEY = 'riscv-sim.workspace.v1';

export function configFromExample(example: ExampleProgram): WorkspaceConfig {
  const { config } = example;
  return {
    ...DEFAULT_CONFIG,
    ...(config.forwarding !== undefined ? { forwarding: config.forwarding } : {}),
    ...(config.predictor !== undefined ? { predictor: config.predictor } : {}),
    initial_registers: { ...(config.initial_registers ?? {}) },
    initial_memory: { ...(config.initial_memory ?? {}) },
  };
}

/**
 * What is sent to the backend. The settings that are not on the screen are
 * fixed here: branches are checked in EX and a
 * program that never ends is stopped after 5000 cycles.
 */
export function toConfigInput(config: WorkspaceConfig): ConfigInput {
  return { ...config, branch_resolution_stage: 'EX', max_cycles: 5000 };
}

export function defaultWorkspace(): Workspace {
  return {
    source: DEFAULT_EXAMPLE.source,
    config: configFromExample(DEFAULT_EXAMPLE),
    exampleId: DEFAULT_EXAMPLE.id,
  };
}

/** Keep only today's settings: an older saved workspace may hold others. */
function knownSettings(saved: Partial<WorkspaceConfig>): WorkspaceConfig {
  return {
    forwarding: saved.forwarding ?? DEFAULT_CONFIG.forwarding,
    predictor: saved.predictor ?? DEFAULT_CONFIG.predictor,
    initial_registers: saved.initial_registers ?? {},
    initial_memory: saved.initial_memory ?? {},
  };
}

/** Read the saved workspace; any storage problem falls back to the default example. */
export function loadWorkspace(): Workspace {
  try {
    const raw = window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<Workspace>;
      if (typeof parsed.source === 'string' && parsed.config) {
        return {
          source: parsed.source,
          config: knownSettings(parsed.config),
          exampleId: parsed.exampleId ?? null,
        };
      }
    }
  } catch {
    // Storage unavailable or corrupt: use the default example.
  }
  return defaultWorkspace();
}

export function saveWorkspace(workspace: Workspace): void {
  try {
    window.localStorage.setItem(WORKSPACE_STORAGE_KEY, JSON.stringify(workspace));
  } catch {
    // Persistence is a convenience; failing to save must not break the app.
  }
}
