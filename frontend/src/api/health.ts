import { apiGet } from './client';

/** Mirrors backend `app.models.health.HealthResponse`. */
export interface HealthResponse {
  status: 'ok';
  service: string;
  version: string;
  api_version: 'v1';
  environment: 'development' | 'test' | 'production';
  active_simulations: number;
}

const ENVIRONMENTS = new Set(['development', 'test', 'production']);

export function isHealthResponse(value: unknown): value is HealthResponse {
  if (typeof value !== 'object' || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    v.status === 'ok' &&
    typeof v.service === 'string' &&
    typeof v.version === 'string' &&
    v.api_version === 'v1' &&
    typeof v.environment === 'string' &&
    ENVIRONMENTS.has(v.environment) &&
    typeof v.active_simulations === 'number' &&
    Number.isInteger(v.active_simulations) &&
    v.active_simulations >= 0
  );
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiGet('/health', isHealthResponse, signal ? { signal } : {});
}
