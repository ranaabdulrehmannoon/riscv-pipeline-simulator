/**
 * Typed HTTP client for the simulator backend.
 *
 * Every response body is validated (a type guard or a Zod schema), so a
 * contract mismatch surfaces as an explicit error instead of `any` leaking
 * into the UI. Error responses are decoded from the backend's envelope.
 */
import type { ZodType } from 'zod';

import { errorEnvelope, type Diagnostic } from './schemas';

export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? '/api';

export type ApiErrorKind = 'network' | 'http' | 'invalid-response';

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  /** Backend error code (e.g. `assembly_error`), when the backend sent one. */
  readonly code: string | null;
  readonly diagnostics: Diagnostic[];

  constructor(
    kind: ApiErrorKind,
    message: string,
    status: number | null = null,
    code: string | null = null,
    diagnostics: Diagnostic[] = [],
  ) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
    this.code = code;
    this.diagnostics = diagnostics;
  }
}

export type TypeGuard<T> = (value: unknown) => value is T;
type Validator<T> = TypeGuard<T> | ZodType<T>;

interface RequestOptions {
  signal?: AbortSignal;
  baseUrl?: string;
}

function validate<T>(validator: Validator<T>, body: unknown, path: string, status: number): T {
  if (typeof validator === 'function') {
    if (validator(body)) return body;
  } else {
    const parsed = validator.safeParse(body);
    if (parsed.success) return parsed.data;
  }
  throw new ApiError(
    'invalid-response',
    `Response from ${path} does not match the expected contract.`,
    status,
  );
}

async function request<T>(
  method: 'GET' | 'POST' | 'DELETE',
  path: string,
  validator: Validator<T> | null,
  body: unknown,
  options: RequestOptions,
): Promise<T> {
  const url = `${options.baseUrl ?? API_BASE_URL}${path}`;
  const init: RequestInit = {
    method,
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    signal: options.signal ?? null,
  };
  if (body !== undefined) init.body = JSON.stringify(body);

  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'AbortError') {
      throw cause;
    }
    throw new ApiError('network', `Cannot reach the backend at ${url}.`);
  }

  if (!response.ok) {
    let envelope: unknown = null;
    try {
      envelope = await response.json();
    } catch {
      // Non-JSON error bodies (e.g. a proxy error page) are reported generically below.
    }
    const parsed = errorEnvelope.safeParse(envelope);
    if (parsed.success) {
      const { code, message, diagnostics } = parsed.data.error;
      throw new ApiError('http', message, response.status, code, diagnostics ?? []);
    }
    throw new ApiError(
      'http',
      `Backend responded with HTTP ${response.status} for ${path}.`,
      response.status,
    );
  }

  if (validator === null) return undefined as T;

  let json: unknown;
  try {
    json = await response.json();
  } catch {
    throw new ApiError(
      'invalid-response',
      `Response from ${path} is not valid JSON.`,
      response.status,
    );
  }
  return validate(validator, json, path, response.status);
}

export function apiGet<T>(
  path: string,
  validator: Validator<T>,
  options: RequestOptions = {},
): Promise<T> {
  return request('GET', path, validator, undefined, options);
}

export function apiPost<T>(
  path: string,
  validator: Validator<T>,
  body?: unknown,
  options: RequestOptions = {},
): Promise<T> {
  return request('POST', path, validator, body, options);
}

export function apiDelete(path: string, options: RequestOptions = {}): Promise<undefined> {
  return request<undefined>('DELETE', path, null, undefined, options);
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return 'Unexpected error.';
}
