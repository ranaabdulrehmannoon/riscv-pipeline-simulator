import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests run against the REAL backend and frontend dev servers.
 * Playwright starts both (or reuses already-running ones outside CI).
 */
const backendDir = fileURLToPath(new URL('../backend', import.meta.url));
const windowsPython = `${backendDir}/.venv/Scripts/python.exe`;
const posixPython = `${backendDir}/.venv/bin/python`;
const python = existsSync(windowsPython) ? windowsPython : posixPython;

const isCI = Boolean(process.env.CI);

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  // The Vite dev server compiles lazy chunks on demand; a few workers keep runs stable.
  workers: 2,
  expect: { timeout: 10_000 },
  forbidOnly: isCI,
  retries: isCI ? 1 : 0,
  reporter: isCI ? 'github' : 'list',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port 8000`,
      cwd: backendDir,
      url: 'http://127.0.0.1:8000/api/health',
      reuseExistingServer: !isCI,
      timeout: 60_000,
    },
    {
      command: 'npm run dev -- --host 127.0.0.1',
      url: 'http://127.0.0.1:5173',
      reuseExistingServer: !isCI,
      timeout: 60_000,
    },
  ],
});
