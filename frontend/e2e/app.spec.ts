/** End-to-end flows against the real backend: every value shown comes from the engine. */
import { expect, test, type Page } from '@playwright/test';

async function loadExample(page: Page, title: string) {
  await page.goto('/editor');
  await page.getByRole('button', { name: /Load example/ }).click();
  await page.getByRole('menuitem', { name: new RegExp(title) }).click();
  await expect(page.getByText(`Example: ${title}`)).toBeVisible();
  await expect(page.getByText(/No errors ·/)).toBeVisible();
}

async function runExample(page: Page, title: string) {
  await loadExample(page, title);
  await page.getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page).toHaveURL(/\/simulator$/);
  await expect(page.getByRole('img', { name: /Pipeline at cycle 0/ })).toBeVisible();
}

const cycleLabel = (page: Page) => page.locator('p[aria-live="polite"]');

test('sidebar navigation reaches every screen', async ({ page }) => {
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Main' });
  for (const name of [
    'Assembly Editor',
    'Pipeline Simulator',
    'Branch Prediction Lab',
    'Performance Comparison',
  ]) {
    await nav.getByRole('link', { name }).click();
    await expect(page.getByRole('heading', { level: 1, name })).toBeVisible();
  }
});

test('editor: load an example, edit it, see errors, format and validate', async ({ page }) => {
  await page.goto('/editor');
  await page.getByRole('button', { name: /Load example/ }).click();
  await page.getByRole('menuitem', { name: /Counting loop/ }).click();
  await expect(page.getByText('Example: Counting loop')).toBeVisible();
  await expect(page.getByText('No errors · 5 instructions')).toBeVisible();

  const editor = page.getByRole('textbox', { name: 'Assembly source' });
  await editor.click();
  await page.keyboard.press('Control+End');
  await page.keyboard.type('\n    mul x1, x2, x3');
  await expect(page.getByText('1 error')).toBeVisible();
  const problems = page.getByRole('list', { name: 'Assembly errors' });
  await expect(problems).toContainText("Unknown instruction 'mul'");

  await problems.getByRole('button').first().click(); // jumps the cursor to the error
  await expect(editor).toBeFocused();

  // Restore the example (loading it replaces the edited source).
  await page.getByRole('button', { name: /Load example/ }).click();
  await page.getByRole('menuitem', { name: /Counting loop/ }).click();
  await expect(page.getByText(/No errors · 5/)).toBeVisible();

  await page.getByRole('button', { name: 'Tidy up' }).click();
  await page.getByRole('button', { name: 'Check' }).click();
  await expect(page.getByText(/No errors · 5/)).toBeVisible();
});

test('simulator: step, step instruction, run to end, rewind, history and reset', async ({
  page,
}) => {
  await runExample(page, 'Counting loop');

  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect(cycleLabel(page)).toHaveText('cycle 1 / 1');
  await expect(page.getByTestId('stage-IF')).toContainText('addi x1, x0, 10');

  await page.getByRole('button', { name: 'Step instruction' }).click();
  await expect(cycleLabel(page)).toHaveText('cycle 5 / 5'); // first retire in cycle 5

  await page.getByRole('button', { name: 'Run to end' }).click();
  await expect(page.getByText('Final registers and memory are correct')).toBeVisible();
  // Sum 10 + 9 + ... + 1 computed by the engine.
  await expect(page.getByTestId('register-x2')).toContainText('55');
  await expect(page.getByTestId('register-x2')).toContainText('0x00000037');
  const finished = (await cycleLabel(page).textContent()) ?? '';
  const last = Number(/\/ (\d+)/.exec(finished)?.[1]);
  expect(last).toBeGreaterThan(30);

  await page.getByRole('button', { name: 'Previous cycle' }).click();
  await expect(page.getByText(`You are looking back at cycle ${last - 1}`)).toBeVisible();
  await page.getByRole('button', { name: 'Back to latest cycle' }).click();
  await expect(cycleLabel(page)).toHaveText(`cycle ${last} / ${last}`);

  await page.getByRole('button', { name: 'Rewind', exact: true }).click();
  await expect(cycleLabel(page)).toHaveText(`cycle ${last - 1} / ${last - 1}`);
  await expect(page.getByText('Final registers and memory are correct')).toBeHidden();

  await page.getByRole('button', { name: 'Reset' }).click();
  await expect(cycleLabel(page)).toHaveText('cycle 0 / 0');
});

test('datapath: Replay shows the signals again, Explanation opens a popup', async ({ page }) => {
  await runExample(page, 'Load-use hazard');
  const replay = page.getByRole('button', { name: 'Replay' });
  await expect(replay).toBeDisabled(); // nothing moves in cycle 0
  await page.getByRole('button', { name: 'Next', exact: true }).click();

  const diagram = page.getByRole('img', { name: /Pipeline at cycle 1/ });
  const progress = () =>
    diagram.evaluate((svg) =>
      Math.max(...svg.getAnimations({ subtree: true }).map((a) => Number(a.currentTime))),
    );
  await expect.poll(progress).toBe(3000); // all signals have arrived
  await replay.click();
  expect(await progress()).toBeLessThan(3000);
  await expect.poll(progress).toBe(3000);

  await page.getByRole('button', { name: 'Explanation' }).click();
  const popup = page.getByRole('dialog', { name: 'What is happening in cycle 1?' });
  await expect(popup).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(popup).toBeHidden();
});

test('simulator: play requests cycles until paused', async ({ page }) => {
  await runExample(page, 'Counting loop');

  await page.locator('button[role="combobox"][aria-label="Playback speed"]').click();
  await page.getByRole('option', { name: 'Fast' }).click();
  await page.getByRole('button', { name: 'Play', exact: true }).click();
  await expect(cycleLabel(page)).toHaveText(/cycle ([3-9]|\d\d) \//, { timeout: 10_000 });
  await page.getByRole('button', { name: 'Pause' }).click();
  const paused = await cycleLabel(page).textContent();
  await page.waitForTimeout(1500);
  await expect(cycleLabel(page)).toHaveText(paused ?? '');
});

test('a wrong prediction shows the flush and the ghost rows', async ({ page }) => {
  await runExample(page, 'Wrong prediction');
  await page.getByRole('button', { name: 'Run to end' }).click();
  await expect(page.getByText('Final registers and memory are correct')).toBeVisible();

  await expect(page.getByTestId('ghost-row').first()).toBeVisible();
  await page.getByRole('button', { name: 'View cycle 4' }).click();
  await expect(page.getByTestId('flush-bracket')).toContainText('FLUSH');
  await expect(page.locator('[data-status="squashed"]').first()).toBeVisible();
  // Wrong-path instructions never wrote x5, x6 or x7.
  await page.getByRole('button', { name: 'Back to latest cycle' }).click();
  for (const register of ['x5', 'x6', 'x7']) {
    await expect(page.getByTestId(`register-${register}`)).toHaveAttribute('data-changed', 'false');
    await expect(page.getByTestId(`register-${register}`)).toContainText('0x00000000');
  }
  await expect(page.getByTestId('register-x8')).toContainText('8');
});

test('the hazard examples give the expected cycles, stalls and forwarding', async ({ page }) => {
  // Instruction scheduling saves two cycles.
  for (const [title, cycles] of [
    ['Scheduling: before', 13],
    ['Scheduling: after', 11],
  ] as const) {
    await runExample(page, title);
    await page.getByRole('button', { name: 'Run to end' }).click();
    await expect(cycleLabel(page)).toHaveText(`cycle ${cycles} / ${cycles}`);
  }

  // Load-use: "and" waits in ID while the load is in EX, then a nop is in EX.
  await runExample(page, 'Load-use stall');
  for (let i = 0; i < 3; i += 1)
    await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect(cycleLabel(page)).toHaveText('cycle 3 / 3');
  await expect(page.getByTestId('stage-ID')).toContainText('STALL: waits for x2');
  await expect(page.getByTestId('hazard-unit')).toHaveAttribute('data-active', 'true');
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect(page.getByTestId('stage-EX')).toContainText('nop');

  // x2 = -20 is forwarded first from MEM, then from WB.
  await runExample(page, 'Forwarding from MEM and WB');
  for (let i = 0; i < 4; i += 1)
    await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect(page.getByTestId('forward-arrow')).toHaveText('forward from MEM to EX: x2 = -20');
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect(page.getByTestId('forward-arrow')).toHaveText('forward from WB to EX: x2 = -20');
});

test('performance comparison and branch lab show engine results', async ({ page }) => {
  await loadExample(page, 'Nested loops');

  await page.goto('/compare');
  await page.locator('button[role="combobox"][aria-label="Comparison"]').click();
  await page.getByRole('option', { name: 'D · All four branch predictors' }).click();
  await page.getByRole('button', { name: 'Run comparison' }).click();
  const results = page.getByRole('table', { name: 'Comparison results' });
  await expect(results.getByRole('row')).toHaveCount(5);
  await expect(results.getByText('fastest').first()).toBeVisible();

  await page.goto('/branch-lab');
  await page.getByRole('button', { name: 'Show branches' }).click();
  await expect(page.getByTestId('branch-row').first()).toBeVisible();
});

for (const viewport of [
  { width: 1280, height: 720 },
  { width: 1366, height: 768 },
  { width: 1440, height: 900 },
]) {
  test(`laptop layout ${viewport.width}x${viewport.height} has no horizontal page scroll`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await runExample(page, 'Load-use hazard');
    await page.getByRole('button', { name: 'Run to end' }).click();
    await expect(page.getByText('Final registers and memory are correct')).toBeVisible();
    for (const path of ['/', '/editor', '/simulator', '/branch-lab', '/compare']) {
      await page.goto(path);
      await page.waitForLoadState('networkidle');
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(overflow, `horizontal overflow on ${path}`).toBeLessThanOrEqual(0);
    }
  });
}

test('narrow screens scroll the datapath instead of shrinking it', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await runExample(page, 'Load-use hazard');

  const svg = page.getByRole('img', { name: /Pipeline at cycle/ });
  const box = await svg.boundingBox();
  expect(box?.width).toBeGreaterThanOrEqual(920);
  const scroller = svg.locator('xpath=..');
  const scrollable = await scroller.evaluate((el) => el.scrollWidth > el.clientWidth);
  expect(scrollable).toBe(true);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
