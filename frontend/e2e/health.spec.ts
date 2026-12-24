import { expect, test } from '@playwright/test';

test.describe('frontend/backend health check', () => {
  test('backend health endpoint responds directly', async ({ request }) => {
    const response = await request.get('http://127.0.0.1:8000/api/health');

    expect(response.status()).toBe(200);
    expect(await response.json()).toMatchObject({ status: 'ok', api_version: 'v1' });
  });

  test('vite dev proxy forwards /api to the backend', async ({ request }) => {
    const response = await request.get('/api/health');

    expect(response.status()).toBe(200);
    expect(await response.json()).toMatchObject({ service: 'riscv-pipeline-simulator-api' });
  });

  test('home page renders', async ({ page }) => {
    await page.goto('/');

    await expect(page).toHaveTitle('RISC-V Pipeline Simulator');
    await expect(
      page.getByRole('heading', { name: 'RISC-V Pipeline Hazard & Branch Prediction Simulator' }),
    ).toBeVisible();
  });

  test('shows an explicit error state when the backend is unreachable', async ({ page }) => {
    await page.route('**/api/assembly/validate', (route) => route.abort('connectionrefused'));

    await page.goto('/editor');

    await expect(page.getByText(/Cannot reach the backend/).first()).toBeVisible();
  });
});
