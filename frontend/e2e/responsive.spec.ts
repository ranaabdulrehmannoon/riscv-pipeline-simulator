/**
 * Responsive layout: every screen at phone and tablet widths, with real data,
 * must fit the viewport horizontally (wide content scrolls inside its own panel).
 */
import { expect, test, type Page } from '@playwright/test';

const VIEWPORTS = [
  { name: 'phone', width: 390, height: 844 },
  { name: 'tablet', width: 768, height: 1024 },
];

async function expectNoPageOverflow(page: Page, where: string) {
  const overflow = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    viewport: window.innerWidth,
  }));
  expect(overflow.scroll, `${where} overflows horizontally`).toBeLessThanOrEqual(
    overflow.viewport + 1,
  );
}

async function visit(page: Page, label: string, heading: RegExp | string) {
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: label }).click();
  await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
}

for (const viewport of VIEWPORTS) {
  test(`every screen fits a ${viewport.name} viewport`, async ({ page }) => {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await page.goto('/');
    await expectNoPageOverflow(page, 'dashboard');

    await page.goto('/editor');
    await page.getByRole('button', { name: /Load example/ }).click();
    await page.getByRole('menuitem', { name: /Nested loops/ }).click();
    await expect(page.getByText(/No errors ·/)).toBeVisible();
    await expectNoPageOverflow(page, 'editor');

    await page.getByRole('button', { name: 'Run', exact: true }).click();
    await expect(page).toHaveURL(/\/simulator$/);
    for (let i = 0; i < 6; i += 1)
      await page.getByRole('button', { name: 'Next', exact: true }).click();
    await expect(page.locator('p[aria-live="polite"]')).toHaveText('cycle 6 / 6');
    await expectNoPageOverflow(page, 'simulator');

    await visit(page, 'Performance Analytics', 'Performance Analytics');
    await expect(page.getByTestId('cycle-equation')).toBeVisible();
    await expectNoPageOverflow(page, 'analytics');

    await visit(page, 'Branch Prediction Lab', 'Branch Prediction Lab');
    await page.getByRole('button', { name: 'Show branches' }).click();
    await expect(page.getByTestId('branch-detail')).toBeVisible();
    await expectNoPageOverflow(page, 'branch lab');

    await visit(page, 'Performance Comparison', 'Performance Comparison');
    await page.getByRole('button', { name: 'Run comparison' }).click();
    await expect(page.getByRole('table', { name: 'Comparison results' })).toBeVisible();
    await expectNoPageOverflow(page, 'comparison');

    await visit(page, 'Dashboard', /RISC-V Pipeline Hazard/);
    await expectNoPageOverflow(page, 'dashboard with a session');
  });
}
