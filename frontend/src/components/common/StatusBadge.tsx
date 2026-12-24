import type { SimulationStatus } from '@/api/schemas';
import { Badge, type BadgeTone } from '@/components/ui/badge';

const STATUS: Record<SimulationStatus, { label: string; tone: BadgeTone }> = {
  ready: { label: 'Ready', tone: 'neutral' },
  running: { label: 'Running', tone: 'info' },
  draining: { label: 'Finishing', tone: 'blue' },
  halted: { label: 'Finished', tone: 'success' },
  faulted: { label: 'Error', tone: 'danger' },
  limit_exceeded: { label: 'Stopped (too long)', tone: 'warning' },
};

export function SessionStatusBadge({ status }: { status: SimulationStatus }) {
  const { label, tone } = STATUS[status];
  return <Badge tone={tone}>{label}</Badge>;
}
