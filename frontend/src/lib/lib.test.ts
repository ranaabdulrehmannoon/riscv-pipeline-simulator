import { describe, expect, it } from 'vitest';

import {
  DEFAULT_CONFIG,
  WORKSPACE_STORAGE_KEY,
  loadWorkspace,
  toConfigInput,
} from '@/state/workspaceModel';

import { presetConfigs } from './compare';
import { ADDRESS_KEY, REGISTER_KEY, formatAssignments, parseAssignments } from './config';
import { EXAMPLES } from './examples';
import { formatPercent, hex32, hexAddress, toSigned32 } from './format';
import { formatAssembly } from './riscv';
import { cycleWindow } from './timeline';

describe('format', () => {
  it('renders 32-bit values', () => {
    expect(toSigned32(0xffffffff)).toBe(-1);
    expect(toSigned32(0x7fffffff)).toBe(2147483647);
    expect(hex32(255)).toBe('0x000000FF');
    expect(hex32(0xfffffffe)).toBe('0xFFFFFFFE');
    expect(hexAddress(20)).toBe('0x0014');
    expect(formatPercent(0.375)).toBe('37.5%');
    expect(formatPercent(null)).toBe('—');
  });
});

describe('formatAssembly', () => {
  it('normalises spacing without changing tokens', () => {
    const source = 'loop:addi   x1 ,x1,-1   # count down\n  lw x2,8( x3 )\nbne x1,x0,loop';

    expect(formatAssembly(source)).toBe(
      [
        'loop: addi x1, x1, -1       # count down',
        '    lw x2, 8(x3)',
        '    bne x1, x0, loop',
        '',
      ].join('\n'),
    );
  });

  it('keeps comment-only lines, labels on their own line and is idempotent', () => {
    const source = '# header\nstart:\n    add x1, x2, x3 // note\n\n\n\nend:\n';
    const once = formatAssembly(source);

    const code = '    add x1, x2, x3'.padEnd(28);
    expect(once).toBe(`# header\nstart:\n${code}// note\n\nend:\n`);
    expect(formatAssembly(once)).toBe(once);
  });

  it('formats every example without losing instructions', () => {
    for (const example of EXAMPLES) {
      const tokens = (s: string) => s.replace(/#.*|\/\/.*/g, '').match(/[^\s,()]+/g) ?? [];
      expect(tokens(formatAssembly(example.source))).toEqual(tokens(example.source));
    }
  });
});

describe('parseAssignments', () => {
  it('parses decimal, negative and hex values', () => {
    expect(parseAssignments('x1 = 5\nx2=-3, X31 = 0x10', REGISTER_KEY)).toEqual({
      values: { x1: 5, x2: -3, x31: 16 },
      error: null,
    });
    expect(parseAssignments('0x10 = -0x1\n4 = 7', ADDRESS_KEY).values).toEqual({
      '0x10': -1,
      '4': 7,
    });
  });

  it('reports the first invalid entry', () => {
    expect(parseAssignments('x1 = 5\nx0 = 1', REGISTER_KEY).error).toContain('x0 = 1');
    expect(parseAssignments('x5 = five', REGISTER_KEY).error).toContain('x5 = five');
    expect(parseAssignments('', REGISTER_KEY)).toEqual({ values: {}, error: null });
  });

  it('round-trips through formatting', () => {
    const values = { x1: 5, x2: -3 };
    expect(parseAssignments(formatAssignments(values), REGISTER_KEY).values).toEqual(values);
  });
});

describe('cycleWindow', () => {
  it('shows everything for short runs and a centred window for long ones', () => {
    expect(cycleWindow(3, 10)).toEqual([1, 10]);
    expect(cycleWindow(100, 500)).toEqual([80, 119]);
    expect(cycleWindow(2, 500)).toEqual([1, 40]);
    expect(cycleWindow(499, 500)).toEqual([461, 500]);
  });
});

describe('presetConfigs', () => {
  it('varies exactly one setting', () => {
    const base = DEFAULT_CONFIG;

    const predictors = presetConfigs('predictors', base);
    expect(predictors.map((p) => p.config.predictor)).toEqual([
      'always_taken',
      'always_not_taken',
      'one_bit',
      'two_bit',
    ]);
    expect(predictors.every((p) => p.config.forwarding === base.forwarding)).toBe(true);
    expect(presetConfigs('forwarding', base).map((p) => p.config.forwarding)).toEqual([
      true,
      false,
    ]);
  });
});

describe('settings sent to the backend', () => {
  it('always checks branches in EX', () => {
    expect(toConfigInput(DEFAULT_CONFIG)).toMatchObject({
      branch_resolution_stage: 'EX',
      max_cycles: 5000,
    });
  });

  it('drops settings that an older version saved and the screens no longer show', () => {
    window.localStorage.setItem(
      WORKSPACE_STORAGE_KEY,
      JSON.stringify({
        source: 'addi x1, x0, 1',
        config: {
          forwarding: false,
          predictor: 'one_bit',
          predictor_initial_state: 'taken',
          branch_resolution_stage: 'MEM',
          max_cycles: 3,
          initial_registers: { x1: 5 },
        },
      }),
    );

    const { config } = loadWorkspace();
    window.localStorage.clear();

    expect(config).toEqual({
      forwarding: false,
      predictor: 'one_bit',
      initial_registers: { x1: 5 },
      initial_memory: {},
    });
    expect(toConfigInput(config).branch_resolution_stage).toBe('EX');
  });
});
