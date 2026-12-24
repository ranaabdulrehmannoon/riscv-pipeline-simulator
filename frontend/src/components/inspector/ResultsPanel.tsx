/** The main results of the run, all from the backend. */
import { CheckCircle2, XCircle } from 'lucide-react';

import type { Metrics, SimulationState } from '@/api/schemas';
import { SessionStatusBadge } from '@/components/common/StatusBadge';
import { Panel, PanelHeader } from '@/components/ui/panel';
import { formatNumber, formatPercent } from '@/lib/format';

export function MetricsGrid({ metrics }: { metrics: Metrics }) {
  const stats = [
    ['Clock cycles', metrics.total_cycles],
    ['Instructions', metrics.retired_instructions],
    ['CPI', formatNumber(metrics.cpi)],
    ['Stall cycles', metrics.data_hazard_stalls],
    ['Flush cycles', metrics.control_hazard_stalls],
    ['Accuracy', formatPercent(metrics.prediction_accuracy)],
  ] as const;
  return (
    <dl className="grid grid-cols-3 gap-x-4 gap-y-3">
      {stats.map(([label, value]) => (
        <div key={label} className="min-w-0">
          <dt className="text-subtle text-xs font-semibold">{label}</dt>
          <dd className="text-foreground mt-0.5 font-mono text-base">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ResultsPanel({ live }: { live: SimulationState }) {
  return (
    <Panel className="self-start">
      <PanelHeader
        title="Results"
        description={live.metrics.partial ? `Up to cycle ${live.cycle}` : 'Whole program'}
        actions={<SessionStatusBadge status={live.status} />}
      />
      <div className="space-y-3 p-4">
        <MetricsGrid metrics={live.metrics} />
        {live.reference_match === true ? (
          <p className="text-success flex items-center gap-1.5 text-sm">
            <CheckCircle2 className="size-4" aria-hidden /> Final registers and memory are correct
          </p>
        ) : live.reference_match === false ? (
          <p className="text-danger flex items-center gap-1.5 text-sm">
            <XCircle className="size-4" aria-hidden /> Final registers or memory are not correct
          </p>
        ) : null}
      </div>
    </Panel>
  );
}
