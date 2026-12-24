/** Endpoint functions for the simulation API (docs/API_SPECIFICATION.md). */
import { apiDelete, apiGet, apiPost } from './client';
import {
  compareResponse,
  executionResponse,
  historyResponse,
  metricsResponse,
  simulationCreated,
  simulationState,
  snapshot,
  timelineResponse,
  validateResponse,
  type SimulationConfig,
} from './schemas';

/** Request config: every field optional, the backend fills defaults. */
export type ConfigInput = Partial<SimulationConfig>;

const sim = (id: string, action = '') =>
  `/simulations/${encodeURIComponent(id)}${action ? `/${action}` : ''}`;

export const simulationsApi = {
  validate: (source: string) => apiPost('/assembly/validate', validateResponse, { source }),

  create: (source: string, config: ConfigInput) =>
    apiPost('/simulations', simulationCreated, { source, config }),

  step: (id: string, cycles = 1) => apiPost(sim(id, 'step'), executionResponse, { cycles }),

  run: (id: string, maxCycles?: number) =>
    apiPost(
      sim(id, 'run'),
      executionResponse,
      maxCycles === undefined ? {} : { max_cycles: maxCycles },
    ),

  reset: (id: string) => apiPost(sim(id, 'reset'), simulationState),

  rewind: (id: string, target: { cycle: number } | { steps: number }) =>
    apiPost(sim(id, 'rewind'), simulationState, target),

  state: (id: string) => apiGet(sim(id, 'state'), simulationState),

  history: (id: string, start: number, end?: number) =>
    apiGet(
      `${sim(id, 'history')}?start=${start}${end === undefined ? '' : `&end=${end}`}`,
      historyResponse,
    ),

  historyCycle: (id: string, cycle: number) => apiGet(sim(id, `history/${cycle}`), snapshot),

  /** The whole run, or only the instructions in the cycle window `[from, to]`. */
  timeline: (id: string, window?: readonly [number, number]) =>
    apiGet(
      window
        ? `${sim(id, 'timeline')}?from_cycle=${window[0]}&to_cycle=${window[1]}`
        : sim(id, 'timeline'),
      timelineResponse,
    ),

  metrics: (id: string) => apiGet(sim(id, 'metrics'), metricsResponse),

  remove: (id: string) => apiDelete(sim(id)),

  compare: (source: string, configs: { label: string; config: ConfigInput }[]) =>
    apiPost('/simulations/compare', compareResponse, { source, configs }),
};
