/**
 * Runtime schemas for every API response (docs/API_SPECIFICATION.md).
 *
 * The schemas are the single source of the TypeScript types (`z.infer`), and
 * every response is parsed through them, so contract drift fails loudly.
 */
import { z } from 'zod';

export const stageName = z.enum(['IF', 'ID', 'EX', 'MEM', 'WB']);
export type StageName = z.infer<typeof stageName>;
export const STAGE_NAMES: readonly StageName[] = stageName.options;

export const simulationStatus = z.enum([
  'ready',
  'running',
  'draining',
  'halted',
  'faulted',
  'limit_exceeded',
]);
export type SimulationStatus = z.infer<typeof simulationStatus>;

export const predictorName = z.enum(['always_taken', 'always_not_taken', 'one_bit', 'two_bit']);
export type PredictorName = z.infer<typeof predictorName>;

export const predictorStateName = z.enum([
  'not_taken',
  'taken',
  'strongly_not_taken',
  'weakly_not_taken',
  'weakly_taken',
  'strongly_taken',
]);
export type PredictorStateName = z.infer<typeof predictorStateName>;

export const resolutionStage = z.enum(['ID', 'EX', 'MEM']);
export type ResolutionStage = z.infer<typeof resolutionStage>;

// ------------------------------------------------------------------ config

export const simulationConfig = z.object({
  forwarding: z.boolean(),
  predictor: predictorName,
  predictor_initial_state: predictorStateName.nullable(),
  predictor_index_bits: z.number().int().nullable(),
  branch_resolution_stage: resolutionStage,
  max_cycles: z.number().int(),
  data_memory_size: z.number().int(),
  initial_registers: z.record(z.string(), z.number().int()),
  initial_memory: z.record(z.string(), z.number().int()),
});
export type SimulationConfig = z.infer<typeof simulationConfig>;

// ------------------------------------------------------------------ program

export const diagnostic = z.object({
  line: z.number().int(),
  column: z.number().int(),
  end_column: z.number().int(),
  severity: z.string(),
  code: z.string(),
  message: z.string(),
});
export type Diagnostic = z.infer<typeof diagnostic>;

export const instruction = z.object({
  id: z.number().int(),
  pc: z.number().int(),
  opcode: z.string(),
  format: z.enum(['R', 'I', 'S', 'B']),
  rd: z.number().int().nullable(),
  rs1: z.number().int().nullable(),
  rs2: z.number().int().nullable(),
  imm: z.number().int().nullable(),
  target_label: z.string().nullable(),
  target_pc: z.number().int().nullable(),
  text: z.string(),
  source_text: z.string(),
  line: z.number().int(),
});
export type Instruction = z.infer<typeof instruction>;

export const program = z.object({
  instructions: z.array(instruction),
  labels: z.record(z.string(), z.number().int()),
  end_pc: z.number().int(),
});
export type Program = z.infer<typeof program>;

export const validateResponse = z.object({
  valid: z.boolean(),
  program: program.nullable(),
  diagnostics: z.array(diagnostic),
});
export type ValidateResponse = z.infer<typeof validateResponse>;

// ------------------------------------------------------------------ events

const eventBase = { cycle: z.number().int(), explanation: z.string() };
const int = z.number().int();

export const pipelineEvent = z.discriminatedUnion('type', [
  z.object({ type: z.literal('fetch'), ...eventBase, seq: int, pc: int, instruction_id: int }),
  z.object({
    type: z.literal('hazard'),
    ...eventBase,
    kind: z.enum(['ex_dependency', 'load_use', 'mem_dependency']),
    consumer_seq: int,
    producer_seq: int,
    registers: z.array(int),
    producer_stage: stageName,
    resolution: z.enum(['forward', 'stall']),
    forward_path: z.string().nullable(),
  }),
  z.object({
    type: z.literal('stall'),
    ...eventBase,
    consumer_seq: int,
    producer_seq: int,
    registers: z.array(int),
    producer_stage: stageName,
    producer_is_load: z.boolean(),
    reason: z.enum(['load_use', 'no_forwarding', 'branch_operand']),
    remaining_cycles: int,
    held_seqs: z.array(int),
    held_registers: z.array(z.string()),
    bubble_inserted_into: z.string(),
  }),
  z.object({
    type: z.literal('forward'),
    ...eventBase,
    consumer_seq: int,
    producer_seq: int,
    register: int,
    operand: z.enum(['rs1', 'rs2']),
    value: int,
    path: z.enum(['EX/MEM->EX', 'MEM/WB->EX', 'EX/MEM->ID']),
  }),
  z.object({
    type: z.literal('branch_predicted'),
    ...eventBase,
    seq: int,
    pc: int,
    predictor: z.string(),
    state: z.string().nullable(),
    seen: z.boolean(),
    predicted_taken: z.boolean(),
    target_pc: int,
    predicted_next_pc: int,
  }),
  z.object({
    type: z.literal('branch_resolved'),
    ...eventBase,
    seq: int,
    pc: int,
    stage: stageName,
    predictor: z.string(),
    fetch_cycle: int,
    state_at_prediction: z.string().nullable(),
    predicted_taken: z.boolean(),
    predicted_next_pc: int,
    actual_taken: z.boolean(),
    correct: z.boolean(),
    target_pc: int,
    actual_next_pc: int,
    redirected: z.boolean(),
    recovery_pc: int.nullable(),
    recovery_cycle: int.nullable(),
    flushed_seqs: z.array(int),
    state_before_update: z.string().nullable(),
    state_after_update: z.string().nullable(),
    lhs: int,
    rhs: int,
  }),
  z.object({
    type: z.literal('flush'),
    ...eventBase,
    branch_seq: int,
    resolution_stage: stageName,
    squashed_seqs: z.array(int),
    flushed_stages: z.array(stageName),
    redirect_pc: int,
    recovery_cycle: int,
  }),
  z.object({
    type: z.literal('register_write'),
    ...eventBase,
    seq: int,
    register: int,
    old: int,
    new: int,
    discarded: z.boolean(),
  }),
  z.object({ type: z.literal('memory_read'), ...eventBase, seq: int, address: int, value: int }),
  z.object({
    type: z.literal('memory_write'),
    ...eventBase,
    seq: int,
    address: int,
    old: int,
    new: int,
  }),
  z.object({ type: z.literal('retire'), ...eventBase, seq: int, instruction_id: int }),
  z.object({
    type: z.literal('fault'),
    ...eventBase,
    seq: int,
    kind: z.enum(['misaligned', 'out_of_bounds']),
    address: int,
  }),
  z.object({ type: z.literal('halt'), ...eventBase, total_cycles: int }),
]);
export type PipelineEvent = z.infer<typeof pipelineEvent>;
export type EventType = PipelineEvent['type'];
export type EventOf<T extends EventType> = Extract<PipelineEvent, { type: T }>;

// ------------------------------------------------------------------ snapshot

const slotStatus = z.enum(['normal', 'stalled', 'squashed']);

export const stageView = z.object({
  stage: stageName,
  kind: z.enum(['instruction', 'bubble', 'empty']),
  seq: int.nullable(),
  instruction_id: int.nullable(),
  pc: int.nullable(),
  text: z.string().nullable(),
  status: slotStatus.nullable(),
  bubble_reason: z.enum(['stall', 'flush']).nullable(),
  speculative: z.boolean(),
});
export type StageView = z.infer<typeof stageView>;

export const pipelineRegister = z.object({
  kind: z.enum(['instruction', 'bubble', 'empty']),
  seq: int.nullable(),
  instruction_id: int.nullable(),
  text: z.string().nullable(),
  bubble_reason: z.enum(['stall', 'flush']).nullable(),
  cause_seq: int.nullable(),
  fields: z.record(z.string(), z.union([z.number(), z.boolean(), z.null()])),
});
export type PipelineRegister = z.infer<typeof pipelineRegister>;

export const predictorSnapshot = z.object({
  kind: z.string(),
  initial_state: z.string().nullable(),
  index_bits: int.nullable(),
  entries: z.array(z.object({ index: int, state: z.string(), pcs: z.array(int) })),
});
export type PredictorSnapshot = z.infer<typeof predictorSnapshot>;

export const memoryWord = z.object({ address: int, value: int });
export type MemoryWord = z.infer<typeof memoryWord>;

export const snapshot = z.object({
  cycle: int,
  status: simulationStatus,
  fetch_pc: int,
  next_pc: int,
  stages: z.array(stageView).length(5),
  pipeline_registers: z.object({
    if_id: pipelineRegister,
    id_ex: pipelineRegister,
    ex_mem: pipelineRegister,
    mem_wb: pipelineRegister,
  }),
  held_fetch_seq: int.nullable(),
  registers: z.array(int).length(32),
  memory: z.array(memoryWord),
  predictor: predictorSnapshot,
  events: z.array(pipelineEvent),
});
export type Snapshot = z.infer<typeof snapshot>;

// ------------------------------------------------------------------ metrics & state

export const metrics = z.object({
  total_cycles: int,
  retired_instructions: int,
  cpi: z.number().nullable(),
  ipc: z.number().nullable(),
  steady_state_cpi: z.number().nullable(),
  data_hazard_stalls: int,
  load_use_stalls: int,
  wrong_path_stalls: int,
  control_hazard_stalls: int,
  branch_recovery_cycles: int,
  bubble_count: int,
  branch_count: int,
  taken_branches: int,
  correct_predictions: int,
  incorrect_predictions: int,
  prediction_accuracy: z.number().nullable(),
  redirects: int,
  wrong_path_instructions_squashed: int,
  forwards_ex_mem_to_ex: int,
  forwards_mem_wb_to_ex: int,
  forwards_ex_mem_to_id: int,
  partial: z.boolean(),
});
export type Metrics = z.infer<typeof metrics>;

export const metricsResponse = z.object({
  simulation_id: z.string(),
  cycle: int,
  status: simulationStatus,
  metrics,
});
export type MetricsResponse = z.infer<typeof metricsResponse>;

export const simulationState = z.object({
  simulation_id: z.string(),
  status: simulationStatus,
  cycle: int,
  finished: z.boolean(),
  config: simulationConfig,
  history: z.object({ first_cycle: int, last_cycle: int }),
  snapshot,
  metrics,
  reference_match: z.boolean().nullable(),
});
export type SimulationState = z.infer<typeof simulationState>;

export const simulationCreated = z.object({
  simulation_id: z.string(),
  program,
  state: simulationState,
});
export type SimulationCreated = z.infer<typeof simulationCreated>;

export const executionResponse = z.object({
  cycles_executed: int,
  stop_reason: z.enum(['halted', 'faulted', 'limit_exceeded', 'cycle_budget']),
  state: simulationState,
});
export type ExecutionResponse = z.infer<typeof executionResponse>;

export const historyResponse = z.object({
  simulation_id: z.string(),
  first_cycle: int,
  last_cycle: int,
  retire_cycles: z.array(int),
  start: int,
  end: int,
  next_start: int.nullable(),
  snapshots: z.array(snapshot),
});
export type HistoryResponse = z.infer<typeof historyResponse>;

const stageVisit = z.object({ cycle: int, stage: stageName, status: slotStatus });
export type StageVisit = z.infer<typeof stageVisit>;

export const timelineEntry = z.object({
  seq: int,
  instruction_id: int,
  pc: int,
  text: z.string(),
  fate: z.enum(['in_flight', 'retired', 'squashed']),
  fetch_cycle: int,
  end_cycle: int.nullable(),
  squashed_by: int.nullable(),
  visits: z.array(stageVisit),
});
export type TimelineEntry = z.infer<typeof timelineEntry>;

export const ghostInstruction = z.object({
  seq: int,
  instruction_id: int,
  text: z.string(),
  pc: int,
  squashed_by_seq: int,
  squashed_by_pc: int,
  squashed_by_text: z.string(),
  fetch_cycle: int,
  squash_cycle: int,
  squashed_in_stage: stageName,
  status: z.literal('squashed'),
  visits: z.array(stageVisit),
});
export type GhostInstruction = z.infer<typeof ghostInstruction>;

export type BranchRecord = EventOf<'branch_resolved'>;

export const timelineResponse = z.object({
  simulation_id: z.string(),
  cycle: int,
  /** Requested cycle window, or null when the response covers the whole run. */
  from_cycle: int.nullable(),
  to_cycle: int.nullable(),
  instructions: z.array(timelineEntry),
  ghosts: z.array(ghostInstruction),
  branches: z.array(pipelineEvent),
});
export type TimelineResponse = z.infer<typeof timelineResponse>;

export const compareResponse = z.object({
  program,
  results: z.array(
    z.object({
      label: z.string(),
      config: simulationConfig,
      status: simulationStatus,
      total_cycles: int,
      metrics,
      registers: z.array(int),
      memory: z.array(memoryWord),
      reference_match: z.boolean().nullable(),
    }),
  ),
});
export type CompareResponse = z.infer<typeof compareResponse>;
export type CompareResult = CompareResponse['results'][number];

export const errorEnvelope = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    diagnostics: z.array(diagnostic).nullable().optional(),
    details: z.array(z.record(z.string(), z.unknown())).nullable().optional(),
  }),
});
