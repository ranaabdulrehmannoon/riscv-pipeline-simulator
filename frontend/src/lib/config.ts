/** Configuration labels and the "key = value" parser used by the config form. */
import type { PredictorName } from '@/api/schemas';

export interface Option<T extends string> {
  value: T;
  label: string;
}

export const PREDICTOR_OPTIONS: readonly Option<PredictorName>[] = [
  { value: 'always_taken', label: 'Always Taken' },
  { value: 'always_not_taken', label: 'Always Not Taken' },
  { value: 'one_bit', label: '1-bit predictor' },
  { value: 'two_bit', label: '2-bit predictor' },
];

export const PREDICTOR_LABEL: Readonly<Record<PredictorName, string>> = {
  always_taken: 'Always Taken',
  always_not_taken: 'Always Not Taken',
  one_bit: '1-bit predictor',
  two_bit: '2-bit predictor',
};

export const REGISTER_KEY = /^x([1-9]|[12]\d|3[01])$/i;
export const ADDRESS_KEY = /^(0x[0-9a-f]+|\d+)$/i;

function parseInteger(text: string): number {
  const negative = text.startsWith('-');
  const body = negative ? text.slice(1) : text;
  const magnitude = /^0x/i.test(body)
    ? Number.parseInt(body.slice(2), 16)
    : Number.parseInt(body, 10);
  return negative ? -magnitude : magnitude;
}

/**
 * Parse `key = value` entries (one per line or comma-separated). Values may be
 * decimal or `0x` hex and negative. Range checks are left to the backend.
 */
export function parseAssignments(
  text: string,
  keyPattern: RegExp,
): { values: Record<string, number>; error: string | null } {
  const values: Record<string, number> = {};
  const entries = text
    .split(/\n|,/)
    .map((entry) => entry.trim())
    .filter(Boolean);
  for (const entry of entries) {
    const match = /^(\S+)\s*=\s*(-?(?:0x[0-9a-f]+|\d+))$/i.exec(entry);
    const key = match?.[1];
    const value = match?.[2];
    if (key === undefined || value === undefined || !keyPattern.test(key)) {
      return { values, error: `Cannot read "${entry}". Use one "key = value" per line.` };
    }
    values[key.toLowerCase()] = parseInteger(value);
  }
  return { values, error: null };
}

export function formatAssignments(values: Readonly<Record<string, number>>): string {
  return Object.entries(values)
    .map(([key, value]) => `${key} = ${value}`)
    .join('\n');
}
