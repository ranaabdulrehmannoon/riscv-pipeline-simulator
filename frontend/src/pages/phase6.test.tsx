/** Integration of analytics, the branch laboratory, explanations and session isolation. */
import { render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { CycleBreakdown } from '@/components/analytics/CycleBreakdown';
import { StateMachine } from '@/components/prediction/StateMachine';
import { formatNumber, formatPercent } from '@/lib/format';
import { fixtures, installFakeBackend } from '@/test/fakeBackend';
import { renderApp } from '@/test/renderApp';

const finalState = fixtures.steps[fixtures.steps.length - 1]!.state;

describe('StateMachine', () => {
  it('highlights a 2-bit transition: Weakly Not Taken to Weakly Taken on a taken branch', () => {
    const { container } = render(
      <StateMachine
        predictor="two_bit"
        before="weakly_not_taken"
        after="weakly_taken"
        actualTaken
      />,
    );

    expect(screen.getByTestId('state-weakly_not_taken')).toHaveAttribute('data-role', 'before');
    expect(screen.getByTestId('state-weakly_taken')).toHaveAttribute('data-role', 'after');
    expect(screen.getByTestId('edge-T-1-2')).toHaveAttribute('data-active', 'true');
    expect(container.querySelectorAll('[data-active="true"]')).toHaveLength(1);
    for (const state of ['SNT', 'WNT', 'WT', 'ST'])
      expect(screen.getByText(state)).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: /Weakly Not Taken to Weakly Taken after a taken branch/ }),
    ).toBeInTheDocument();
  });

  it('uses the self-loop when the counter saturates', () => {
    render(
      <StateMachine
        predictor="two_bit"
        before="strongly_taken"
        after="strongly_taken"
        actualTaken
      />,
    );

    expect(screen.getByTestId('state-strongly_taken')).toHaveAttribute('data-role', 'after');
    expect(screen.getByTestId('edge-loop-T-3')).toHaveAttribute('data-active', 'true');
  });

  it('moves left on a not-taken outcome', () => {
    render(
      <StateMachine
        predictor="two_bit"
        before="weakly_taken"
        after="weakly_not_taken"
        actualTaken={false}
      />,
    );

    expect(screen.getByTestId('edge-NT-2-1')).toHaveAttribute('data-active', 'true');
  });

  it('draws the 1-bit machine and explains static predictors', () => {
    const { unmount } = render(
      <StateMachine predictor="one_bit" before="taken" after="not_taken" actualTaken={false} />,
    );
    expect(screen.getByTestId('edge-NT-1-0')).toHaveAttribute('data-active', 'true');
    unmount();

    render(<StateMachine predictor="always_taken" before={null} after={null} actualTaken />);
    expect(screen.getByText(/This predictor has no states/)).toBeInTheDocument();
  });
});

describe('CycleBreakdown', () => {
  it('shows the cycle accounting of a halted run', () => {
    render(<CycleBreakdown metrics={finalState.metrics} />);

    const m = finalState.metrics;
    expect(screen.getByTestId('cycle-equation')).toHaveTextContent(
      `${m.total_cycles} = ${m.retired_instructions} + 4 + ${m.data_hazard_stalls} + ${m.control_hazard_stalls} ✓`,
    );
  });
});

describe('performance analytics page', () => {
  it('offers to run the program when there is no simulation', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/analytics');

    await user.click(
      await screen.findByRole('button', { name: /Run current program/ }, { timeout: 10_000 }),
    );

    await screen.findByTestId('metric-value-total_cycles');
    expect(backend.callsTo('/run')).toHaveLength(1);
    expect(backend.callsTo('/metrics').length).toBeGreaterThan(0);
  });

  it('displays exactly the backend metrics', async () => {
    installFakeBackend();
    const { user } = renderApp('/simulator');
    await user.click(
      await screen.findByRole('button', { name: /Start simulation/ }, { timeout: 10_000 }),
    );
    await user.click(await screen.findByRole('button', { name: /Run to end/ }));
    await screen.findByText('Final registers and memory are correct');

    await user.click(screen.getByRole('link', { name: 'Performance Analytics' }));

    const m = finalState.metrics;
    await waitFor(
      () => {
        expect(screen.getByTestId('metric-value-total_cycles')).toHaveTextContent(
          String(m.total_cycles),
        );
      },
      { timeout: 10_000 },
    );
    const expected: Record<string, string> = {
      retired_instructions: String(m.retired_instructions),
      cpi: formatNumber(m.cpi),
      prediction_accuracy: formatPercent(m.prediction_accuracy),
      branch_count: String(m.branch_count),
      correct_predictions: String(m.correct_predictions),
      incorrect_predictions: String(m.incorrect_predictions),
      data_hazard_stalls: String(m.data_hazard_stalls),
      control_hazard_stalls: String(m.control_hazard_stalls),
      wrong_path_instructions_squashed: String(m.wrong_path_instructions_squashed),
    };
    for (const [key, value] of Object.entries(expected)) {
      expect(screen.getByTestId(`metric-value-${key}`)).toHaveTextContent(value);
    }
    expect(screen.getByTestId('cycle-equation')).toHaveTextContent('✓');
  });
});

describe('branch prediction laboratory', () => {
  it('steps through every branch with its prediction, outcome and recovery', async () => {
    installFakeBackend();
    const { user } = renderApp('/branch-lab');
    const branches = fixtures.timeline.branches.filter((b) => b.type === 'branch_resolved');

    await user.click(
      await screen.findByRole('button', { name: /Show branches/ }, { timeout: 10_000 }),
    );

    expect(await screen.findByText(`Branch 1 of ${branches.length}`)).toBeInTheDocument();
    const first = branches[0]!;
    const detail = screen.getByTestId('branch-detail');
    expect(detail).toHaveTextContent(first.correct ? 'correct' : 'wrong');
    if (first.redirected && first.recovery_pc !== null) {
      expect(detail).toHaveTextContent(
        `next fetch from 0x${first.recovery_pc.toString(16).toUpperCase().padStart(4, '0')}`,
      );
      expect(
        within(detail).getByRole('list', { name: 'Flushed instructions' }).children,
      ).toHaveLength(first.flushed_seqs.length);
    }

    await user.click(screen.getByRole('button', { name: 'Next branch' }));
    expect(screen.getByText(`Branch 2 of ${branches.length}`)).toBeInTheDocument();
    const rows = screen.getAllByTestId('branch-row');
    expect(rows[1]).toHaveAttribute('aria-selected', 'true');

    await user.click(rows[0]!);
    expect(screen.getByText(`Branch 1 of ${branches.length}`)).toBeInTheDocument();
  });
});

describe('workflow integration', () => {
  it('explains the displayed cycle with the engine events', async () => {
    installFakeBackend();
    const { user } = renderApp('/simulator');
    await user.click(
      await screen.findByRole('button', { name: /Start simulation/ }, { timeout: 10_000 }),
    );
    await user.click(await screen.findByRole('button', { name: 'Explanation' }));
    expect(screen.getByRole('dialog', { name: 'What is happening in cycle 0?' })).toHaveTextContent(
      'The pipeline is empty',
    );
    await user.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).toBeNull();

    for (let i = 0; i < 4; i += 1) {
      await user.click(screen.getByRole('button', { name: 'Next' }));
      await screen.findByRole('img', { name: new RegExp(`Pipeline at cycle ${i + 1}`) });
    }

    const stall = fixtures.steps[3]!.state.snapshot.events.find((e) => e.type === 'stall');
    await user.click(screen.getByRole('button', { name: 'Explanation' }));
    const panel = screen.getByRole('list', { name: 'Cycle explanations' });
    expect(within(panel).getByText(/^Why is ".+" waiting\?$/)).toBeInTheDocument();
    expect(within(panel).getByText(stall?.explanation ?? '')).toBeInTheDocument();
  });

  it('requests only the pipeline-diagram window of the timeline', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/simulator');
    await user.click(
      await screen.findByRole('button', { name: /Start simulation/ }, { timeout: 10_000 }),
    );
    for (let i = 0; i < 3; i += 1) {
      await user.click(screen.getByRole('button', { name: 'Next' }));
      await screen.findByRole('img', { name: new RegExp(`Pipeline at cycle ${i + 1}`) });
    }

    const requests = backend.callsTo('/timeline').map((c) => c.path);
    expect(requests.length).toBeGreaterThan(0);
    expect(requests.every((path) => path.includes('from_cycle='))).toBe(true);
    expect(requests.at(-1)).toContain('from_cycle=1&to_cycle=3');
    // The diagram still lists every instruction fetched by cycle 3.
    expect(screen.getAllByTestId('instruction-row').length).toBe(
      fixtures.timeline.instructions.filter((i) => i.fetch_cycle <= 3).length,
    );
  });

  it('a new simulation does not inherit anything from the previous one', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/editor');
    await user.click(await screen.findByRole('button', { name: 'Run' }, { timeout: 10_000 }));
    await user.click(
      await screen.findByRole('button', { name: /Run to end/ }, { timeout: 10_000 }),
    );
    await screen.findByText('Final registers and memory are correct');
    expect(backend.calls.some((c) => c.method === 'DELETE')).toBe(false);

    await user.click(screen.getByRole('link', { name: 'Assembly Editor' }));
    await user.click(await screen.findByRole('button', { name: 'Run' }, { timeout: 10_000 }));

    await screen.findByRole('img', { name: /Pipeline at cycle 0/ });
    expect(screen.queryByText('Final registers and memory are correct')).toBeNull();
    expect(screen.getByText(/start the diagram/)).toBeInTheDocument();
    expect(
      screen
        .getAllByTestId(/^register-x\d+$/)
        .every((row) => row.textContent.includes('0x00000000')),
    ).toBe(true);
    await waitFor(() => {
      expect(backend.calls.some((c) => c.method === 'DELETE')).toBe(true);
    });
  });
});
