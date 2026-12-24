/** Whole-app tests: routing, editor, simulation controls, loading and error states. */
import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { errorResponse, fixtures, installFakeBackend } from '@/test/fakeBackend';
import { fixtureWorkspace, renderApp } from '@/test/renderApp';

const cycleLabel = () =>
  screen.getByText((_, el) => el?.tagName === 'P' && /^cycle \d+ \/ \d+$/.test(el.textContent));

async function startSimulation(user: ReturnType<typeof renderApp>['user']) {
  await user.click(await screen.findByRole('button', { name: /Start simulation/ }));
  await screen.findByRole('img', { name: /Pipeline at cycle 0/ });
}

describe('navigation', () => {
  it('moves between every screen from the sidebar', async () => {
    installFakeBackend();
    const { user } = renderApp('/');
    const nav = screen.getByRole('navigation', { name: 'Main' });

    expect(
      screen.getByRole('heading', { level: 1, name: /RISC-V Pipeline Hazard/ }),
    ).toBeInTheDocument();
    for (const [link, heading] of [
      ['Assembly Editor', 'Assembly Editor'],
      ['Pipeline Simulator', 'Pipeline Simulator'],
      ['Branch Prediction Lab', 'Branch Prediction Lab'],
      ['Performance Analytics', 'Performance Analytics'],
      ['Performance Comparison', 'Performance Comparison'],
      ['Dashboard', /RISC-V Pipeline Hazard/],
    ] as const) {
      await user.click(within(nav).getByRole('link', { name: link }));
      // Lazy-loaded screens may take a moment to load their chunk on first visit.
      expect(
        await screen.findByRole('heading', { level: 1, name: heading }, { timeout: 10_000 }),
      ).toBeInTheDocument();
      expect(within(nav).getByRole('link', { name: link })).toHaveAttribute('aria-current', 'page');
    }
  }, 30_000);

  it('shows the screens as icons while the sidebar is closed', async () => {
    installFakeBackend();
    const { user } = renderApp('/');
    expect(screen.queryByRole('navigation', { name: 'Quick navigation' })).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Hide sidebar' }));
    const rail = screen.getByRole('navigation', { name: 'Quick navigation' });
    expect(within(rail).getAllByRole('link')).toHaveLength(6);
    await user.click(within(rail).getByRole('link', { name: 'Assembly Editor' }));
    expect(
      await screen.findByRole(
        'heading',
        { level: 1, name: 'Assembly Editor' },
        { timeout: 10_000 },
      ),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Show sidebar' }));
    expect(screen.queryByRole('navigation', { name: 'Quick navigation' })).toBeNull();
  }, 30_000);

  it('shows a not-found screen for unknown routes', () => {
    installFakeBackend();
    renderApp('/nowhere');

    expect(screen.getByText('Page not found')).toBeInTheDocument();
  });

  it('the editor menu loads an example program', async () => {
    installFakeBackend();
    const { user } = renderApp('/editor');

    await user.click(await screen.findByRole('button', { name: /Load example/ }));
    await user.click(await screen.findByRole('menuitem', { name: /Counting loop/ }));

    expect(await screen.findByText('Example: Counting loop')).toBeInTheDocument();
    expect(screen.getByTestId('assembly-editor')).toHaveTextContent('Sum 1..10 into x2');
  });

  it('dashboard runs the current program and opens the simulator', async () => {
    installFakeBackend();
    const { user } = renderApp('/');

    expect(screen.queryByText('Example programs')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Run this program' }));

    expect(await screen.findByRole('img', { name: /Pipeline at cycle/ })).toBeInTheDocument();
  });

  it('switches to dark mode, remembers it, and has the switch on every screen', async () => {
    installFakeBackend();
    const { user } = renderApp('/');

    await user.click(screen.getByRole('button', { name: 'Dark mode' }));
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
    expect(window.localStorage.getItem('riscv-sim.theme')).toBe('dark');

    const nav = screen.getByRole('navigation', { name: 'Main' });
    for (const name of [
      'Assembly Editor',
      'Pipeline Simulator',
      'Branch Prediction Lab',
      'Performance Analytics',
      'Performance Comparison',
    ]) {
      await user.click(within(nav).getByRole('link', { name }));
      await screen.findByRole('heading', { level: 1, name }, { timeout: 10_000 });
      expect(screen.getByRole('button', { name: 'Dark mode' })).toHaveAttribute(
        'aria-pressed',
        'true',
      );
    }

    await user.click(screen.getByRole('button', { name: 'Dark mode' }));
    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
  }, 30_000);

  it('dashboard shows no metrics until a simulation exists', () => {
    installFakeBackend();
    renderApp('/');

    expect(screen.getByText(/No simulation yet/)).toBeInTheDocument();
    expect(screen.queryByText('CPI')).toBeNull();
  });
});

describe('assembly editor', () => {
  it('validates the program automatically', async () => {
    installFakeBackend();
    renderApp('/editor');

    expect(await screen.findByText(/No errors · 6/)).toBeInTheDocument();
    expect(screen.getByTestId('assembly-editor')).toHaveTextContent('bne x1, x0, loop');
  });

  it('shows diagnostics for invalid assembly and lists them as problems', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/editor', {
      ...fixtureWorkspace,
      source: 'add x1, x2\nmul x3, x4, x5\n',
    });

    await screen.findByText('2 errors');
    await user.click(screen.getByRole('button', { name: 'Check' }));

    const problems = screen.getByRole('list', { name: 'Assembly errors' });
    expect(within(problems).getAllByRole('button')).toHaveLength(2);
    expect(within(problems).getByText(/expects 3 operands/)).toBeInTheDocument();
    expect(within(problems).getByText(/Unknown instruction 'mul'/)).toBeInTheDocument();
    expect(backend.callsTo('/assembly/validate').length).toBeGreaterThanOrEqual(2);
  });

  it('formats the source', async () => {
    installFakeBackend();
    const { user } = renderApp('/editor', { ...fixtureWorkspace, source: 'addi   x1 ,x0,5\n' });

    await user.click(screen.getByRole('button', { name: /Tidy up/ }));

    await waitFor(() => {
      expect(screen.getByTestId('assembly-editor')).toHaveTextContent('addi x1, x0, 5');
    });
  });

  it('runs the program and opens the simulator', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/editor');

    await user.click(screen.getByRole('button', { name: 'Run' }));

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Pipeline Simulator' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /Pipeline at cycle 0/ })).toBeInTheDocument();
    const create = backend.callsTo('/simulations').find((c) => c.method === 'POST');
    expect(create?.body).toMatchObject({
      source: fixtures.source,
      config: { predictor: 'always_not_taken' },
    });
  });

  it('keeps assembly errors from Run inline in the editor', async () => {
    installFakeBackend();
    const { user } = renderApp('/editor', { ...fixtureWorkspace, source: 'mul x3, x4, x5\n' });

    await user.click(screen.getByRole('button', { name: 'Run' }));

    expect(await screen.findByRole('list', { name: 'Assembly errors' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1, name: 'Assembly Editor' })).toBeInTheDocument();
  });

  it('reports a failed validation request', async () => {
    const backend = installFakeBackend();
    backend.fail((call) =>
      call.path === '/assembly/validate' ? errorResponse(500, 'internal_error', 'boom') : undefined,
    );
    renderApp('/editor');

    expect(await screen.findByText('Could not check the program')).toBeInTheDocument();
  });
});

describe('simulation controls', () => {
  it('starts from the empty state and steps one cycle', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/simulator');

    expect(screen.getByText('No simulation running')).toBeInTheDocument();
    await startSimulation(user);
    await user.click(screen.getByRole('button', { name: 'Next' }));

    await screen.findByRole('img', { name: /Pipeline at cycle 1/ });
    expect(cycleLabel()).toHaveTextContent('cycle 1 / 1');
    const fetched = fixtures.steps[0]!.state.snapshot.stages[0]!.text ?? '';
    expect(screen.getByTestId('stage-IF')).toHaveTextContent(fetched);
    expect(backend.callsTo('/step')).toHaveLength(1);
  });

  it('steps one instruction: requests cycles until the next retire', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/simulator');
    await startSimulation(user);

    await user.click(screen.getByRole('button', { name: /Step instruction/ }));

    // The first retire in the recorded run happens in cycle 5.
    await screen.findByRole('img', { name: /Pipeline at cycle 5/ });
    expect(backend.callsTo('/step')).toHaveLength(5);
  });

  it('runs to the end and shows the final registers, memory and reference check', async () => {
    const { user } = renderApp('/simulator');
    installFakeBackend();
    await startSimulation(user);

    await user.click(screen.getByRole('button', { name: /Run to end/ }));

    expect(await screen.findByText('Final registers and memory are correct')).toBeInTheDocument();
    expect(screen.getAllByText('Finished').length).toBeGreaterThan(0);
    const finalRegisters = fixtures.steps[fixtures.steps.length - 1]!.state.snapshot.registers;
    expect(screen.getByTestId('register-x3')).toHaveTextContent(String(finalRegisters[3]));
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Play' })).toBeDisabled();
  });

  it('rewinds one cycle and resets to cycle 0 through the backend', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/simulator');
    await startSimulation(user);
    await user.click(screen.getByRole('button', { name: /Run to end/ }));
    await screen.findByText('Final registers and memory are correct');

    await user.click(screen.getByRole('button', { name: /^Rewind$/ }));
    await screen.findByRole('img', { name: /Pipeline at cycle 15/ });
    expect(backend.callsTo('/rewind')[0]?.body).toEqual({ steps: 1 });

    await user.click(screen.getByRole('button', { name: /Reset/ }));
    await screen.findByRole('img', { name: /Pipeline at cycle 0/ });
    expect(backend.callsTo('/reset')).toHaveLength(1);
  });

  it('navigates recorded history without changing the engine, then rewinds to it', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/simulator');
    await startSimulation(user);
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await screen.findByRole('img', { name: /Pipeline at cycle 1/ });
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await screen.findByRole('img', { name: /Pipeline at cycle 2/ });

    await user.click(screen.getByRole('button', { name: 'Previous cycle' }));

    await screen.findByRole('img', { name: /Pipeline at cycle 1/ });
    expect(screen.getByText(/You are looking back at cycle 1/)).toBeInTheDocument();
    expect(cycleLabel()).toHaveTextContent('cycle 1 / 2');
    expect(backend.callsTo('/step')).toHaveLength(2);

    // Next walks forward through the recorded cycles without running anything.
    await user.click(screen.getByRole('button', { name: 'Next' }));
    expect(cycleLabel()).toHaveTextContent('cycle 2 / 2');
    expect(backend.callsTo('/step')).toHaveLength(2);
    await user.click(screen.getByRole('button', { name: 'Previous cycle' }));
    await user.click(screen.getByRole('button', { name: /Rewind to 1/ }));
    await waitFor(() => {
      expect(cycleLabel()).toHaveTextContent('cycle 1 / 1');
    });
    expect(backend.callsTo('/rewind')[0]?.body).toEqual({ cycle: 1 });

    await user.click(screen.getByRole('button', { name: 'Next' }));
    await user.click(screen.getByRole('button', { name: 'Previous cycle' }));
    await user.click(screen.getByRole('button', { name: /Back to latest cycle/ }));
    expect(cycleLabel()).toHaveTextContent('cycle 2 / 2');
  });

  it('plays by requesting cycles from the backend and pause stops requests', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/simulator');
    await startSimulation(user);

    await user.click(screen.getByRole('button', { name: 'Play' }));
    // The first cycle comes at once, the next one after the (very slow) delay.
    await screen.findByRole('img', { name: /Pipeline at cycle 1/ });
    await screen.findByRole('img', { name: /Pipeline at cycle 2/ }, { timeout: 6000 });
    await user.click(screen.getByRole('button', { name: 'Pause' }));
    const stepsAtPause = backend.callsTo('/step').length;

    await new Promise((resolve) => setTimeout(resolve, 4300));
    expect(backend.callsTo('/step').length).toBe(stepsAtPause);
    expect(screen.getByRole('button', { name: 'Play' })).toBeEnabled();
  }, 20_000);

  it('shows a loading state while the simulation is created', async () => {
    installFakeBackend();
    let release: () => void = () => undefined;
    // Hold the create request open so the loading state stays visible.
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const original = globalThis.fetch;
    globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const href = input instanceof Request ? input.url : input.toString();
      if (href.endsWith('/simulations') && init?.method === 'POST') await gate;
      return original(input, init);
    };
    const { user } = renderApp('/simulator');

    await user.click(screen.getByRole('button', { name: /Start simulation/ }));
    expect(await screen.findByText('Creating simulation…')).toBeInTheDocument();
    release();
    await screen.findByRole('img', { name: /Pipeline at cycle 0/ });
  });

  it('reports a failed step and keeps the controls usable', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/simulator');
    await startSimulation(user);
    backend.fail((call) =>
      call.path.includes('/step')
        ? errorResponse(500, 'internal_error', 'An unexpected error occurred; it has been logged.')
        : undefined,
    );

    await user.click(screen.getByRole('button', { name: 'Next' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('An unexpected error occurred');
    await user.click(within(alert).getByRole('button', { name: 'Dismiss error' }));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByRole('button', { name: 'Next' })).toBeEnabled();
  });

  it('offers to restart an expired simulation', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/simulator');
    await startSimulation(user);
    backend.fail((call) =>
      call.path.includes('/step')
        ? errorResponse(404, 'session_not_found', "Simulation 'x' does not exist or has expired.")
        : undefined,
    );

    await user.click(screen.getByRole('button', { name: 'Next' }));

    expect(await screen.findByText(/does not exist or has expired/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Start a new simulation' })).toBeInTheDocument();
  });
});

describe('labs', () => {
  it('performance comparison runs every configuration on the backend', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/compare');

    await user.click(screen.getByRole('button', { name: /Run comparison/ }));

    const table = await screen.findByRole('table', { name: 'Comparison results' });
    for (const result of fixtures.compare.results) {
      const row = within(table).getByText(result.label).closest('tr');
      expect(row).toHaveTextContent(String(result.total_cycles));
    }
    // Default preset A: forwarding on vs off, everything else identical.
    const body = backend.callsTo('/simulations/compare')[0]?.body as {
      source: string;
      configs: {
        label: string;
        config: { forwarding: boolean; predictor: string; initial_memory: object };
      }[];
    };
    expect(body.source).toBe(fixtures.source);
    expect(body.configs.map((c) => c.config.forwarding)).toEqual([true, false]);
    expect(new Set(body.configs.map((c) => c.config.predictor)).size).toBe(1);
    expect(body.configs.every((c) => JSON.stringify(c.config.initial_memory) === '{"0":5}')).toBe(
      true,
    );
    expect(within(table).getAllByText('fastest').length).toBeGreaterThan(0);
    expect(
      screen.getByRole('list', { name: 'Why are the results different?' }),
    ).toBeInTheDocument();
  });

  it('performance comparison reports failures', async () => {
    const backend = installFakeBackend();
    backend.fail((call) =>
      call.path === '/simulations/compare'
        ? errorResponse(400, 'invalid_config', 'Bad configuration.')
        : undefined,
    );
    const { user } = renderApp('/compare');

    await user.click(screen.getByRole('button', { name: /Run comparison/ }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Bad configuration.');
  });

  it('branch lab shows every resolved branch and cleans up its session', async () => {
    const backend = installFakeBackend();
    const { user } = renderApp('/branch-lab');

    await user.click(screen.getByRole('button', { name: /Show branches/ }));

    const rows = await screen.findAllByTestId('branch-row');
    expect(rows).toHaveLength(fixtures.timeline.branches.length);
    expect(rows[0]).toHaveTextContent('bne x1, x0, loop');
    expect(screen.getByRole('list', { name: 'Flushed instructions' })).toBeInTheDocument();
    await waitFor(() => {
      expect(backend.calls.some((c) => c.method === 'DELETE')).toBe(true);
    });
  });
});
