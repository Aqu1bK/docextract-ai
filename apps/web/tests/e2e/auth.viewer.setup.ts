// docextract-ai/apps/web/tests/e2e/auth.viewer.setup.ts

import path from 'node:path';

import { expect, test as setup } from '@playwright/test';

/**
 * Viewer auth setup — the same UI login as the admin setup, saved for
 * the `viewer` project. The viewer role is the read surface's
 * least-privileged caller, so its saved session is what the scope tests
 * assert against.
 */
const AUTH_FILE = path.join(__dirname, '.auth', 'viewer.json');

setup('authenticate as the demo viewer', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Email').fill('viewer@demo.docextract.ai');
  await page.getByLabel('Password').fill('DemoViewer123!');
  await page.getByRole('button', { name: 'Sign in' }).click();

  await expect(page).toHaveURL(/\/dashboard/);
  await page.waitForLoadState('networkidle');

  await page.context().storageState({ path: AUTH_FILE });
});
