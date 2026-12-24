/** Example programs. All are run by the backend. */
import type { ConfigInput } from '@/api/simulations';

export interface ExampleProgram {
  id: string;
  title: string;
  summary: string;
  focus: 'hazards' | 'forwarding' | 'branches' | 'memory';
  source: string;
  config: ConfigInput;
}

export const EXAMPLES: readonly ExampleProgram[] = [
  {
    id: 'forwarding',
    title: 'Forwarding from MEM and WB',
    summary: 'sub writes x2 and the next instructions need it.',
    focus: 'forwarding',
    source: `# x2 changes from 10 to -20
    sub  x2, x1, x3         # x2 = 10 - 30 = -20
    and  x12, x2, x5        # x2: forward from MEM to EX
    or   x13, x6, x2        # x2: forward from WB to EX
    add  x14, x2, x2        # x2: read from the registers
    sw   x15, 100(x2)       # address 100 - 20 = 80
`,
    config: { initial_registers: { x1: 10, x2: 10, x3: 30, x5: 7, x6: 1, x15: 15 } },
  },
  {
    id: 'load-use-stall',
    title: 'Load-use stall',
    summary: 'A nop goes into EX because the load is not ready.',
    focus: 'hazards',
    source: `# Load-use data hazard
    lw   x2, 20(x1)
    and  x4, x2, x5         # needs x2 right after the load: 1 stall
    or   x8, x2, x6
    add  x9, x4, x2
    sub  x1, x6, x7
`,
    config: { initial_registers: { x5: 7, x6: 1, x7: 3 }, initial_memory: { '20': 6 } },
  },
  {
    id: 'schedule-before',
    title: 'Scheduling: before',
    summary: 'The program in its first order: 2 stalls, 13 cycles.',
    focus: 'hazards',
    source: `# a = b + e, c = b + f (13 cycles)
    lw   x1, 0(x0)
    lw   x2, 8(x0)
    add  x3, x1, x2         # stall
    sw   x3, 24(x0)
    lw   x4, 16(x0)
    add  x5, x1, x4         # stall
    sw   x5, 32(x0)
`,
    config: { initial_memory: { '0': 1, '8': 2, '16': 3 } },
  },
  {
    id: 'schedule-after',
    title: 'Scheduling: after',
    summary: 'The same program in a better order: no stall, 11 cycles.',
    focus: 'hazards',
    source: `# The third load is moved up (11 cycles)
    lw   x1, 0(x0)
    lw   x2, 8(x0)
    lw   x4, 16(x0)
    add  x3, x1, x2
    sw   x3, 24(x0)
    add  x5, x1, x4
    sw   x5, 32(x0)
`,
    config: { initial_memory: { '0': 1, '8': 2, '16': 3 } },
  },
  {
    id: 'load-use',
    title: 'Load-use hazard',
    summary: 'The next instruction needs the loaded value: one stall, then forward from WB to EX.',
    focus: 'hazards',
    source: `# Load-use hazard and forwarding
    lw   x1, 0(x0)          # x1 = M[0]
    add  x3, x1, x4         # needs x1 right away: 1 stall
    sub  x5, x3, x1         # x3: forward from MEM to EX
    sw   x5, 8(x0)          # x5: forward from MEM to EX
`,
    config: { initial_memory: { '0': 21 }, initial_registers: { x4: 4 } },
  },
  {
    id: 'dependency-chain',
    title: 'Dependency chain',
    summary: 'Every instruction needs the one before it. Try it with forwarding on and off.',
    focus: 'forwarding',
    source: `# Every instruction depends on the previous one
    addi x1, x0, 3
    add  x2, x1, x1         # forward from MEM to EX
    sub  x3, x2, x1         # from MEM and from WB (x2 and x1)
    add  x4, x3, x2
    xor  x5, x4, x1
    and  x6, x5, x2
    or   x7, x6, x1
    slt  x8, x7, x4
`,
    config: {},
  },
  {
    id: 'sum-loop',
    title: 'Counting loop',
    summary: 'Adds 10 + 9 + … + 1. The branch is taken 9 times, then not taken.',
    focus: 'branches',
    source: `# Sum 1..10 into x2
    addi x1, x0, 10         # counter
    addi x2, x0, 0          # sum
loop:
    add  x2, x2, x1
    addi x1, x1, -1
    bne  x1, x0, loop       # taken 9 times, then not taken
`,
    config: { predictor: 'two_bit' },
  },
  {
    id: 'nested-loops',
    title: 'Nested loops',
    summary: 'A loop inside a loop. Good for comparing the 1-bit and 2-bit predictors.',
    focus: 'branches',
    source: `# Outer loop runs the inner loop twice
    addi x2, x0, 2
outer:
    addi x1, x0, 3
inner:
    addi x1, x1, -1
    bne  x1, x0, inner
    addi x2, x2, -1
    bne  x2, x0, outer
`,
    config: { predictor: 'two_bit' },
  },
  {
    id: 'array-sum',
    title: 'Array sum',
    summary: 'Adds four numbers from memory and stores the sum.',
    focus: 'memory',
    source: `# Sum M[0..12] and store the result at M[16]
    addi x1, x0, 0          # pointer
    addi x2, x0, 4          # elements left
    addi x3, x0, 0          # sum
loop:
    lw   x4, 0(x1)
    add  x3, x3, x4         # load-use stall every iteration
    addi x1, x1, 4
    addi x2, x2, -1
    bne  x2, x0, loop
    sw   x3, 16(x0)
`,
    config: { initial_memory: { '0': 5, '4': -3, '8': 10, '12': 7 } },
  },
  {
    id: 'misprediction',
    title: 'Wrong prediction',
    summary: 'The branch is taken but predicted not taken: ghost instructions and a flush.',
    focus: 'branches',
    source: `# Wrong instructions are fetched until the branch is checked in EX
    addi x1, x0, 1
    beq  x1, x1, skip       # always taken
    addi x5, x0, 5          # wrong path
    addi x6, x0, 6          # wrong path
    addi x7, x0, 7          # wrong path
skip:
    addi x8, x0, 8
`,
    config: { predictor: 'always_not_taken' },
  },
];

function firstExample(): ExampleProgram {
  const first = EXAMPLES.find((example) => example.id === 'load-use');
  if (first === undefined) throw new Error('the first example is missing');
  return first;
}

export const DEFAULT_EXAMPLE: ExampleProgram = firstExample();
