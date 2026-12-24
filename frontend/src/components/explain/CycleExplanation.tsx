import { CircleHelp, Lightbulb } from 'lucide-react';

import type { Snapshot } from '@/api/schemas';
import { Badge, type BadgeTone } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { explainCycle, type CycleQuestion } from '@/lib/explanations';

const TOPIC: Record<CycleQuestion['topic'], { label: string; tone: BadgeTone }> = {
  stall: { label: 'stall', tone: 'warning' },
  hazard: { label: 'data hazard', tone: 'warning' },
  forward: { label: 'forwarding', tone: 'info' },
  prediction: { label: 'prediction', tone: 'branch' },
  outcome: { label: 'branch', tone: 'branch' },
  flush: { label: 'flush', tone: 'danger' },
  fault: { label: 'error', tone: 'danger' },
  write: { label: 'write', tone: 'success' },
  halt: { label: 'finished', tone: 'success' },
};

/** A button that opens "What is happening in this cycle?", answered with the engine's own explanations. */
export function CycleExplanation({
  snapshot,
  texts,
}: {
  snapshot: Snapshot;
  texts: ReadonlyMap<number, string>;
}) {
  const questions = explainCycle(snapshot, texts);
  return (
    <Dialog
      title={`What is happening in cycle ${snapshot.cycle}?`}
      trigger={
        <Button>
          <Lightbulb className="text-warning" aria-hidden /> Explanation
        </Button>
      }
    >
      {questions.length === 0 ? (
        <p className="text-muted px-4 py-5 text-sm" data-testid="explanation-quiet">
          {snapshot.cycle === 0
            ? 'The pipeline is empty. Press "Next" to fetch the first instruction.'
            : 'Nothing special: every instruction just moves to its next stage.'}
        </p>
      ) : (
        <ul className="divide-border divide-y" aria-label="Cycle explanations">
          {questions.map((q) => (
            <li key={q.question} className="px-4 py-3" data-testid={`explanation-${q.topic}`}>
              <div className="flex flex-wrap items-center gap-2">
                <CircleHelp className="text-primary size-4 shrink-0" aria-hidden />
                <p className="text-foreground text-sm font-medium">{q.question}</p>
                <Badge tone={TOPIC[q.topic].tone}>{TOPIC[q.topic].label}</Badge>
              </div>
              <ul className="mt-1.5 space-y-1 pl-6">
                {q.answers.map((answer, index) => (
                  <li key={index} className="text-foreground/85 text-sm leading-relaxed">
                    {answer}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
