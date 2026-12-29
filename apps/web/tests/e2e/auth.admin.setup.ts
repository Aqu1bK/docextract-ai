// docextract-ai/apps/web/tests/e2e/auth.admin.setup.ts

import path from 'node:path';

import { expect, test as setup } from '@playwright/test';

/**
 * Admin auth setup — sign in through the real login form once and save
 * the session for every test in the `admin` project (storageState reuse:
 * one UI login per run instead of one per test).
 */
const AUTH_FILE = path.join(__dirname, '.auth', 'admin.json');

setup('authenticate as the demo admin', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Email').fill('admin@demo.docextract.ai');
  await page.getByLabel('Password').fill('DemoAdmin123!');
  await page.getByRole('button', { name: 'Sign in' }).click();

  // The login form redirects server-sorted straight to the dashboard.
  await expect(page).toHaveURL(/\/dashboard/);
  await page.waitForLoadState('networkidle');

  await page.context().storageState({ path: AUTH_FILE });
});
