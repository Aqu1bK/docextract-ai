// docextract-ai/apps/web/playwright.config.ts

import path from 'node:path';

import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright config — the recruiter flow against the local Docker stack.
 *
 * Lives at the app root so `npx playwright test` (and `npm run test:e2e`)
 * discover it from the working directory; testDir and every relative path
 * resolve against this file's location (playwright.dev/docs/api/
 * class-testconfig — testDir defaults to the config file's directory).
 * The E2E specs are excluded from vitest's include on purpose — the two
 * runners stay on mutually exclusive globs (repo observation #8, fixed in
 * the same commit as this move).
 *
 * Auth is reused, not repeated: two setup projects sign in through the
 * real login form once and persist `storageState` files under
 * tests/e2e/.auth (gitignored); the `admin` and `viewer` projects depend
 * on their setup and start every test already signed in (see
 * playwright.dev/docs/auth). workers: 1 keeps the run sequential — the
 * specs share one seeded world and the viewer's scope assertions must
 * observe it after the admin flow has run.
 *
 * Diagnostics ride the failure path only: trace and video are
 * retain-on-failure, screenshots only-on-failure — green runs cost
 * nothing, failed runs leave full evidence in tests/e2e/test-results/.
 */

const E2E_DIR = path.join(__dirname, 'tests', 'e2e');
const AUTH_DIR = path.join(E2E_DIR, '.auth');

export default defineConfig({
  testDir: E2E_DIR,
  outputDir: path.join(E2E_DIR, 'test-results'),
  globalSetup: path.join(E2E_DIR, 'global-setup.ts'),
  timeout: 180_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [
    ['list'],
    ['html', { open: 'never', outputFolder: path.join(E2E_DIR, 'playwright-report') }],
  ],
  use: {
    baseURL: 'http://localhost:3000',
    trace: 'retain-on-failure',
    video: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'setup-admin', testMatch: /auth\.admin\.setup\.ts/, use: { ...devices['Desktop Chrome'] } },
    { name: 'setup-viewer', testMatch: /auth\.viewer\.setup\.ts/, use: { ...devices['Desktop Chrome'] } },
    {
      name: 'admin',
      dependencies: ['setup-admin'],
      testIgnore: /scope\.viewer/,
      use: {
        ...devices['Desktop Chrome'],
        storageState: path.join(AUTH_DIR, 'admin.json'),
      },
    },
    {
      name: 'viewer',
      dependencies: ['setup-viewer'],
      testMatch: /scope\.viewer/,
      use: {
        ...devices['Desktop Chrome'],
        storageState: path.join(AUTH_DIR, 'viewer.json'),
      },
    },
  ],
});
