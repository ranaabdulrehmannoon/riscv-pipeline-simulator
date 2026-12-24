import { describe, expect, it, vi } from 'vitest';

import { ApiError, apiGet } from './client';
import { isHealthResponse } from './health';

const validHealth = {
  status: 'ok',
  service: 'riscv-pipeline-simulator-api',
  version: '0.1.0',
  api_version: 'v1',
  environment: 'development',
  active_simulations: 0,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('apiGet', () => {
  it('returns the validated body and calls the prefixed URL', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(validHealth));
    vi.stubGlobal('fetch', fetchMock);

    const result = await apiGet('/health', isHealthResponse, { baseUrl: '/api' });

    expect(result).toEqual(validHealth);
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/health',
      expect.objectContaining({ method: 'GET' }),
    );
  });

  it('raises an http ApiError for non-2xx responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'x' }, 503)));

    const error = await apiGet('/health', isHealthResponse).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ kind: 'http', status: 503 });
  });

  it('raises a network ApiError when fetch rejects', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

    await expect(apiGet('/health', isHealthResponse)).rejects.toMatchObject({ kind: 'network' });
  });

  it('raises an invalid-response ApiError when the contract does not match', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ status: 'ok' })));

    await expect(apiGet('/health', isHealthResponse)).rejects.toMatchObject({
      kind: 'invalid-response',
    });
  });

  it('raises an invalid-response ApiError for non-JSON bodies', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>', { status: 200 })));

    await expect(apiGet('/health', isHealthResponse)).rejects.toMatchObject({
      kind: 'invalid-response',
    });
  });

  it('propagates aborts without wrapping them', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockRejectedValue(new DOMException('The operation was aborted.', 'AbortError')),
    );

    await expect(apiGet('/health', isHealthResponse)).rejects.toHaveProperty('name', 'AbortError');
  });
});

describe('isHealthResponse', () => {
  it('accepts a valid payload', () => {
    expect(isHealthResponse(validHealth)).toBe(true);
  });

  it.each([
    null,
    'ok',
    { ...validHealth, status: 'down' },
    { ...validHealth, api_version: 'v2' },
    { ...validHealth, environment: 'staging' },
    { ...validHealth, version: 1 },
    { ...validHealth, active_simulations: -1 },
    { ...validHealth, active_simulations: undefined },
  ])('rejects %j', (payload) => {
    expect(isHealthResponse(payload)).toBe(false);
  });
});
