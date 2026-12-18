// docextract-ai/apps/web/tests/e2e/playwright.config.ts

import path from 'node:path';

import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright config — the recruiter flow against the local Docker stack.
 *
 * Auth is reused, not repeated: two setup projects sign in through the
 * real login form once and persist `storageState` files under `.auth/`
 * (gitignored); the `admin` and `viewer` projects depend on their setup
 * and start every test already signed in (see the Playwright docs on
 * https://playwright.dev/docs/auth). workers: 1 keeps the run
 * sequential — the specs share one seeded world and the viewer's scope
 * assertions must observe it after the admin flow has run.
 *
 * Diagnostics ride the failure path only: trace and video are
 * retain-on-failure, screenshots only-on-failure — green runs cost
 * nothing, failed runs leave full evidence in test-results/.
 */

const AUTH_DIR = path.join(__dirname, '.auth');

export default defineConfig({
  testDir: __dirname,
  outputDir: path.join(__dirname, 'test-results'),
  globalSetup: path.join(__dirname, 'global-setup.ts'),
  timeout: 180_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [
    ['list'],
    ['html', { open: 'never', outputFolder: path.join(__dirname, 'playwright-report') }],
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
