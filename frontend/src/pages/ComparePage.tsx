import { BarChart3, Info, Lightbulb, Play, TriangleAlert } from 'lucide-react';
import { useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { errorMessage } from '@/api/client';
import type { CompareResult } from '@/api/schemas';
import { simulationsApi } from '@/api/simulations';
import { EmptyState, ErrorBanner, LoadingState } from '@/components/common/Feedback';
import { SessionStatusBadge } from '@/components/common/StatusBadge';
import { PageHeader } from '@/components/layout/AppShell';
import { Button } from '@/components/ui/button';
import { Panel, PanelHeader } from '@/components/ui/panel';
import { Select } from '@/components/ui/select';
import { PRESETS, presetConfigs, type Preset } from '@/lib/compare';
import { formatNumber, formatPercent } from '@/lib/format';
import { comparisonInsights, type Insight } from '@/lib/insights';
import { useWorkspace } from '@/state/hooks';

const tooltipStyle = {
  backgroundColor: 'var(--color-surface)',
  border: '1px solid var(--color-border-strong)',
  borderRadius: 6,
  color: 'var(--color-foreground)',
  fontSize: 13,
};
const axisTick = { fill: 'var(--color-muted)', fontSize: 12 };
const BAR_COLOR = 'var(--color-chart-main)';
// Matches the analytics cycle breakdown.
const DATA_STALL = 'var(--color-chart-data)';
const CONTROL_STALL = 'var(--color-chart-control)';

interface ChartRow {
  label: string;
  value: number;
}

function SingleMetricChart({
  title,
  data,
  digits,
  unit = '',
}: {
  title: string;
  data: ChartRow[];
  digits: number;
  unit?: string;
}) {
  return (
    <figure className="min-w-0" aria-label={title}>
      <figcaption className="text-foreground mb-2 text-xs font-medium">{title}</figcaption>
      <div className="h-56">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--color-border)" />
            <XAxis
              dataKey="label"
              tick={axisTick}
              axisLine={{ stroke: 'var(--color-border-strong)' }}
              tickLine={false}
              interval={0}
            />
            <YAxis tick={axisTick} axisLine={false} tickLine={false} width={44} />
            <Tooltip
              cursor={{ fill: 'var(--color-surface-raised)' }}
              contentStyle={tooltipStyle}
              labelStyle={{ color: 'var(--color-foreground)' }}
              itemStyle={{ color: 'var(--color-foreground)' }}
              formatter={(value) => [
                typeof value === 'number' ? `${value.toFixed(digits)}${unit}` : String(value),
                title,
              ]}
            />
            <Bar
              isAnimationActive={false}
              dataKey="value"
              name={title}
              fill={BAR_COLOR}
              radius={[4, 4, 0, 0]}
              maxBarSize={44}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function StallChart({ results }: { results: CompareResult[] }) {
  const data = results.map((r) => ({
    label: r.label,
    data: r.metrics.data_hazard_stalls,
    control: r.metrics.control_hazard_stalls,
  }));
  return (
    <figure className="min-w-0" aria-label="Lost cycles">
      <figcaption className="text-foreground mb-2 text-xs font-medium">Lost cycles</figcaption>
      <div className="h-56">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barGap={2}>
            <CartesianGrid vertical={false} stroke="var(--color-border)" />
            <XAxis
              dataKey="label"
              tick={axisTick}
              axisLine={{ stroke: 'var(--color-border-strong)' }}
              tickLine={false}
              interval={0}
            />
            <YAxis
              tick={axisTick}
              axisLine={false}
              tickLine={false}
              width={44}
              allowDecimals={false}
            />
            <Tooltip
              cursor={{ fill: 'var(--color-surface-raised)' }}
              contentStyle={tooltipStyle}
              labelStyle={{ color: 'var(--color-foreground)' }}
              itemStyle={{ color: 'var(--color-foreground)' }}
            />
            <Legend
              wrapperStyle={{ fontSize: 12 }}
              formatter={(value: string) => (
                <span style={{ color: 'var(--color-muted)' }}>{value}</span>
              )}
            />
            <Bar
              isAnimationActive={false}
              dataKey="data"
              name="Stall cycles"
              fill={DATA_STALL}
              radius={[4, 4, 0, 0]}
              maxBarSize={32}
            />
            <Bar
              isAnimationActive={false}
              dataKey="control"
              name="Flush cycles"
              fill={CONTROL_STALL}
              radius={[4, 4, 0, 0]}
              maxBarSize={32}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function ResultsTable({ results }: { results: CompareResult[] }) {
  const best = Math.min(...results.map((r) => r.total_cycles));
  const headings = [
    'Setting',
    'Clock cycles',
    'CPI',
    'Stall cycles',
    'Flush cycles',
    'Wrong predictions',
    'Accuracy',
  ];
  return (
    <div className="scrollbar-thin overflow-x-auto">
      <table className="w-full min-w-[44rem] text-sm" aria-label="Comparison results">
        <thead className="text-subtle text-xs">
          <tr className="border-border border-b">
            {headings.map((heading, index) => (
              <th
                key={heading}
                className={
                  index === 0
                    ? 'px-4 py-2 text-left font-medium'
                    : 'px-3 py-2 text-right font-medium'
                }
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {results.map((result) => {
            const m = result.metrics;
            const cells = [
              result.total_cycles,
              formatNumber(m.cpi),
              m.data_hazard_stalls,
              m.control_hazard_stalls,
              m.incorrect_predictions,
              formatPercent(m.prediction_accuracy),
            ];
            return (
              <tr key={result.label} className="border-border/50 border-b">
                <td className="text-foreground px-4 py-2.5 whitespace-nowrap">
                  {result.label}
                  {result.total_cycles === best ? (
                    <span className="text-success ml-2 text-xs font-semibold">fastest</span>
                  ) : null}
                  {result.status !== 'halted' ? (
                    <span className="ml-2">
                      <SessionStatusBadge status={result.status} />
                    </span>
                  ) : null}
                </td>
                {cells.map((cell, index) => (
                  <td key={index} className="px-3 py-2.5 text-right font-mono">
                    {cell}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function InsightList({ insights }: { insights: Insight[] }) {
  return (
    <ul className="space-y-2 p-4" aria-label="Why are the results different?">
      {insights.map((insight, index) => {
        const Icon =
          insight.tone === 'warning'
            ? TriangleAlert
            : insight.tone === 'success'
              ? Lightbulb
              : Info;
        const color =
          insight.tone === 'warning'
            ? 'text-warning'
            : insight.tone === 'success'
              ? 'text-success'
              : 'text-primary';
        return (
          <li key={index} className="flex gap-2.5 text-sm leading-relaxed">
            <Icon className={`${color} mt-0.5 size-4 shrink-0`} aria-hidden />
            <span className="text-foreground/90">{insight.text}</span>
          </li>
        );
      })}
    </ul>
  );
}

export function ComparePage() {
  const workspace = useWorkspace();
  const [preset, setPreset] = useState<Preset>('forwarding');
  const [results, setResults] = useState<CompareResult[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await simulationsApi.compare(
        workspace.source,
        presetConfigs(preset, workspace.config),
      );
      setResults(response.results);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
  };

  // Only worth a chart when the setting changes it.
  const accuracyDiffers = new Set(results?.map((r) => r.metrics.prediction_accuracy ?? 0)).size > 1;

  return (
    <>
      <PageHeader
        title="Performance Comparison"
        description="Runs your program several times and changes only one setting, so you can see what that setting does."
        actions={
          <>
            <Select
              label="Comparison"
              className="w-80"
              value={preset}
              options={PRESETS}
              onChange={setPreset}
            />
            <Button variant="primary" onClick={() => void run()} disabled={loading}>
              <Play aria-hidden /> {loading ? 'Running…' : 'Run comparison'}
            </Button>
          </>
        }
      />
      {error ? (
        <ErrorBanner
          message={error}
          onDismiss={() => {
            setError(null);
          }}
        />
      ) : null}
      {loading ? <LoadingState label="Running…" className="mt-4" /> : null}
      {!loading && results === null ? (
        <EmptyState
          icon={<BarChart3 className="size-8" />}
          title="No comparison yet"
          className="mt-4"
        >
          Choose what to compare and press Run comparison. It uses the program from the editor.
        </EmptyState>
      ) : null}
      {results !== null && !loading ? (
        <div className="mt-4 space-y-4">
          <Panel>
            <PanelHeader title="Results" />
            <ResultsTable results={results} />
          </Panel>
          <Panel>
            <PanelHeader title="Why are the results different?" />
            <InsightList insights={comparisonInsights(results)} />
          </Panel>
          <Panel className="grid gap-6 p-4 lg:grid-cols-2">
            <SingleMetricChart
              title="Clock cycles"
              digits={0}
              data={results.map((r) => ({ label: r.label, value: r.total_cycles }))}
            />
            <StallChart results={results} />
            {accuracyDiffers ? (
              <SingleMetricChart
                title="Prediction accuracy (%)"
                digits={1}
                unit="%"
                data={results.map((r) => ({
                  label: r.label,
                  value: (r.metrics.prediction_accuracy ?? 0) * 100,
                }))}
              />
            ) : (
              <p className="text-muted self-center text-sm">
                {results.some((r) => r.metrics.branch_count > 0)
                  ? 'Prediction accuracy is the same in every run.'
                  : 'This program executes no branches, so there is no prediction accuracy to compare.'}
              </p>
            )}
          </Panel>
        </div>
      ) : null}
    </>
  );
}
