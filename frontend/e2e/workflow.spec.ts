/**
 * The complete Phase 6 workflow against the real backend, with the values the
 * UI shows cross-checked against the API.
 */
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

const API = 'http://127.0.0.1:8000/api';

type Metrics = Record<string, number | boolean | null>;

async function backendState(request: APIRequestContext, id: string) {
  const response = await request.get(`${API}/simulations/${id}/state`);
  expect(response.ok()).toBe(true);
  return (await response.json()) as {
    cycle: number;
    snapshot: { registers: number[] };
    metrics: Metrics;
  };
}

/** Press Run and read the id of the new simulation from the backend's answer. */
async function runAndGetId(page: Page): Promise<string> {
  const created = page.waitForResponse(
    (r) => r.url().endsWith('/api/simulations') && r.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Run', exact: true }).click();
  const body = (await (await created).json()) as { simulation_id: string };
  return body.simulation_id;
}

async function selectOption(page: Page, label: string, option: string) {
  // Target the visible Radix trigger (Radix also renders a hidden native <select>).
  await page.locator(`button[role="combobox"][aria-label="${label}"]`).click();
  await page.getByRole('option', { name: option, exact: true }).click();
}

function formatted(key: string, value: number | boolean | null): string {
  if (value === null) return '—';
  if (key === 'prediction_accuracy') return `${((value as number) * 100).toFixed(1)}%`;
  if (key === 'cpi') return (value as number).toFixed(2);
  return String(value);
}

test('write, validate, configure, run, inspect, rewind, compare and analyse', async ({
  page,
  request,
}) => {
  // 1-3. write assembly (from an example), validate, choose a configuration
  await page.goto('/editor');
  await page.getByRole('button', { name: /Load example/ }).click();
  await page.getByRole('menuitem', { name: /Array sum/ }).click();
  await expect(page.getByText(/No errors · 9 instructions/)).toBeVisible();
  await page.getByRole('switch', { name: 'Forwarding' }).click();
  await selectOption(page, 'Branch predictor', '1-bit predictor');

  // 4. backend creates the simulation with exactly that configuration
  const id = await runAndGetId(page);
  await expect(page).toHaveURL(/\/simulator$/);
  await expect(page.getByText(/forwarding off · 1-bit predictor/)).toBeVisible();
  expect(id).toMatch(/^[0-9a-f]{32}$/);

  // 5-7. execute cycle by cycle; the UI shows the engine state and explains the stall
  for (let i = 0; i < 8; i += 1)
    await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect(page.locator('p[aria-live="polite"]')).toHaveText('cycle 8 / 8');
  const atEight = await backendState(request, id);
  expect(atEight.cycle).toBe(8);
  await page.getByRole('button', { name: 'Explanation' }).click();
  const explanations = page.getByRole('list', { name: 'Cycle explanations' });
  await expect(explanations).toBeVisible();
  await page.getByRole('button', { name: 'Close' }).click();

  // 8-9. run to the end; predictions, mispredictions and recovery are recorded
  await page.getByRole('button', { name: 'Run to end' }).click();
  await expect(page.getByText('Final registers and memory are correct')).toBeVisible();
  const final = await backendState(request, id);
  for (const register of [3, 4]) {
    const raw = final.snapshot.registers[register] ?? 0;
    const signed = raw >= 2 ** 31 ? raw - 2 ** 32 : raw;
    await expect(page.getByTestId(`register-x${register}`)).toContainText(String(signed));
  }
  const branches = await request.get(`${API}/simulations/${id}/timeline`);
  const history = (await branches.json()) as { branches: { cycle: number; correct?: boolean }[] };
  const wrong = history.branches.find((b) => b.correct === false)?.cycle ?? 0;
  await page.getByRole('button', { name: `View cycle ${wrong}`, exact: true }).click();
  await expect(page.getByTestId('flush-bracket')).toBeVisible();
  await page.getByRole('button', { name: 'Explanation' }).click();
  await expect(page.getByTestId('explanation-flush')).toContainText('What is flushed?');
  await page.getByRole('button', { name: 'Close' }).click();

  // 10. rewind to an earlier cycle: the UI and the backend agree, and continuing
  //     reproduces exactly the same final result
  await page.getByRole('button', { name: 'View cycle 12' }).click();
  await page.getByRole('button', { name: 'Rewind to 12' }).click();
  await expect(page.locator('p[aria-live="polite"]')).toHaveText('cycle 12 / 12');
  const rewound = await backendState(request, id);
  expect(rewound.cycle).toBe(12);
  await expect(page.getByTestId('register-x1')).toContainText(
    String(rewound.snapshot.registers[1]),
  );
  await page.getByRole('button', { name: 'Run to end' }).click();
  await expect(page.getByText('Final registers and memory are correct')).toBeVisible();
  const replayed = await backendState(request, id);
  expect(replayed.metrics).toEqual(final.metrics);
  expect(replayed.snapshot.registers).toEqual(final.snapshot.registers);

  // 12. analytics page shows exactly the backend metrics
  await page
    .getByRole('navigation', { name: 'Main' })
    .getByRole('link', { name: 'Performance Analytics' })
    .click();
  await expect(page.getByTestId('cycle-equation')).toContainText('✓');
  const metricsResponse = await request.get(`${API}/simulations/${id}/metrics`);
  const { metrics } = (await metricsResponse.json()) as { metrics: Metrics };
  for (const key of [
    'total_cycles',
    'retired_instructions',
    'cpi',
    'prediction_accuracy',
    'branch_count',
    'correct_predictions',
    'incorrect_predictions',
    'data_hazard_stalls',
    'control_hazard_stalls',
    'wrong_path_instructions_squashed',
  ]) {
    await expect(page.getByTestId(`metric-value-${key}`)).toHaveText(
      formatted(key, metrics[key] ?? null),
    );
  }

  // 11. compare configurations with the same program and initial memory
  await page
    .getByRole('navigation', { name: 'Main' })
    .getByRole('link', { name: 'Performance Comparison' })
    .click();
  for (const [preset, runs] of [
    ['A · Forwarding on vs off', 2],
    ['B · Always Taken vs Always Not Taken', 2],
    ['C · 1-bit vs 2-bit predictor', 2],
    ['D · All four branch predictors', 4],
  ] as const) {
    await selectOption(page, 'Comparison', preset);
    await page.getByRole('button', { name: 'Run comparison' }).click();
    await expect(
      page.getByRole('table', { name: 'Comparison results' }).getByRole('row'),
    ).toHaveCount(runs + 1);
    await expect(page.getByRole('list', { name: 'Why are the results different?' })).toBeVisible();
    for (const chart of ['Clock cycles', 'Lost cycles']) {
      await expect(page.getByRole('figure', { name: chart })).toBeVisible();
    }
  }
});

test('branch laboratory shows the 2-bit state machine for each branch', async ({ page }) => {
  await page.goto('/editor');
  await page.getByRole('button', { name: /Load example/ }).click();
  await page.getByRole('menuitem', { name: /Nested loops/ }).click();
  await expect(page.getByText(/No errors ·/)).toBeVisible();
  await page
    .getByRole('navigation', { name: 'Main' })
    .getByRole('link', { name: 'Branch Prediction Lab' })
    .click();
  await selectOption(page, 'Predictor', '2-bit predictor');
  await page.getByRole('button', { name: 'Show branches' }).click();

  const machine = page.getByRole('img', { name: /2-bit predictor state machine/ });
  await expect(machine).toBeVisible();
  for (const state of ['SNT', 'WNT', 'WT', 'ST'])
    await expect(machine.getByText(state, { exact: true })).toBeVisible();
  await expect(machine.locator('[data-role="after"]')).toHaveCount(1);
  await expect(machine.locator('[data-active="true"]')).toHaveCount(1);

  const heading = page.getByText(/^Branch 1 of \d+$/);
  const total = Number(/of (\d+)/.exec((await heading.textContent()) ?? '')?.[1]);
  expect(total).toBeGreaterThan(4);
  await page.getByRole('button', { name: 'Next branch' }).click();
  await expect(page.getByText(`Branch 2 of ${total}`)).toBeVisible();
  await expect(page.getByTestId('branch-detail')).toContainText(/correct|wrong/);
});

test('a new simulation with a different configuration starts clean', async ({ page }) => {
  await page.goto('/editor');
  await page.getByRole('button', { name: /Load example/ }).click();
  await page.getByRole('menuitem', { name: /Counting loop/ }).click();
  const firstId = await runAndGetId(page);
  await page.getByRole('button', { name: 'Run to end' }).click();
  await expect(page.getByText('Final registers and memory are correct')).toBeVisible();

  await page
    .getByRole('navigation', { name: 'Main' })
    .getByRole('link', { name: 'Assembly Editor' })
    .click();
  await selectOption(page, 'Branch predictor', 'Always Taken');
  const secondId = await runAndGetId(page);

  await expect(page.locator('p[aria-live="polite"]')).toHaveText('cycle 0 / 0');
  expect(secondId).not.toBe(firstId);
  await expect(page.getByText(/forwarding on · Always Taken/)).toBeVisible();
  await page.getByRole('button', { name: 'Explanation' }).click();
  await expect(page.getByTestId('explanation-quiet')).toBeVisible();
  await page.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByTestId('register-x2')).toContainText('0x00000000');
  const old = await page.request.get(`${API}/simulations/${firstId}/state`);
  expect(old.status()).toBe(404); // the previous session was released
});
