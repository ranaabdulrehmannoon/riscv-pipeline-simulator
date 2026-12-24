/**
 * Turn one cycle's engine events into short questions and answers.
 * The answers are the engine's own event explanations; this module only
 * chooses the question that each event answers.
 */
import type { PipelineEvent, Snapshot } from '@/api/schemas';

export interface CycleQuestion {
  topic:
    | 'stall'
    | 'hazard'
    | 'forward'
    | 'prediction'
    | 'outcome'
    | 'flush'
    | 'fault'
    | 'write'
    | 'halt';
  question: string;
  answers: string[];
}

function textOf(seq: number, snapshot: Snapshot, texts: ReadonlyMap<number, string>): string {
  const inStage = snapshot.stages.find((view) => view.seq === seq)?.text;
  return inStage ?? texts.get(seq) ?? `instruction #${seq}`;
}

export function explainCycle(
  snapshot: Snapshot,
  texts: ReadonlyMap<number, string>,
): CycleQuestion[] {
  const questions: CycleQuestion[] = [];
  const add = (topic: CycleQuestion['topic'], question: string, answer: string) => {
    const existing = questions.find((q) => q.question === question);
    // One value used for both operands gives the same sentence twice: say it once.
    if (existing) {
      if (!existing.answers.includes(answer)) existing.answers.push(answer);
    } else questions.push({ topic, question, answers: [answer] });
  };
  const hasStall = snapshot.events.some((e) => e.type === 'stall');

  for (const event of snapshot.events) {
    const ask = (e: PipelineEvent): void => {
      switch (e.type) {
        case 'stall':
          add(
            'stall',
            `Why is "${textOf(e.consumer_seq, snapshot, texts)}" waiting?`,
            e.explanation,
          );
          return;
        case 'hazard':
          // A stalling hazard is already answered by the stall explanation.
          if (e.resolution === 'stall' && hasStall) return;
          add(
            'hazard',
            `Is there a data hazard for "${textOf(e.consumer_seq, snapshot, texts)}"?`,
            e.explanation,
          );
          return;
        case 'forward':
          add(
            'forward',
            `Where does "${textOf(e.consumer_seq, snapshot, texts)}" get x${e.register} from?`,
            e.explanation,
          );
          return;
        case 'branch_predicted':
          add(
            'prediction',
            `What is the prediction for "${textOf(e.seq, snapshot, texts)}"?`,
            e.explanation,
          );
          return;
        case 'branch_resolved':
          add(
            'outcome',
            `Was the prediction for "${textOf(e.seq, snapshot, texts)}" correct?`,
            e.explanation,
          );
          return;
        case 'flush':
          add('flush', 'What is flushed?', e.explanation);
          return;
        case 'fault':
          add('fault', 'Why did the program stop?', e.explanation);
          return;
        case 'register_write':
        case 'memory_write':
          add('write', 'What is written in this cycle?', e.explanation);
          return;
        case 'halt':
          add('halt', 'Is the program finished?', e.explanation);
          return;
        case 'fetch':
        case 'retire':
        case 'memory_read':
          return;
      }
    };
    ask(event);
  }
  return questions;
}
