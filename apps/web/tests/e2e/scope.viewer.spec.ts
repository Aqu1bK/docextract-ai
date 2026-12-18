// docextract-ai/apps/web/tests/e2e/scope.viewer.spec.ts

import { expect, test } from '@playwright/test';

/**
 * Viewer scope (Phase 12.2) — the read-only role's honest walls.
 *
 * The viewer holds documents:view_approved only: no Upload surface in
 * the nav, a register of approved samples only, and a direct URL to a
 * job-function surface redirected to the dashboard by requireCapability
 * (lib/guards.ts — UX, not security; the backend enforces the same
 * capability server-side).
 */
test.describe.configure({ mode: 'serial' });

test('viewer nav hides the Upload surface', async ({ page }) => {
  await page.goto('/dashboard');

  await expect(page.getByRole('link', { name: 'Upload' })).toHaveCount(0);
});

test('viewer register shows only approved sample documents', async ({ page }) => {
  await page.goto('/documents');

  await expect(page.getByText('sample-invoice.pdf')).toBeVisible();
  await expect(page.getByText('sample-bill-of-lading.pdf')).toBeVisible();
  // The admin flow's uploaded document (needs_review) never appears in
  // the viewer's approved-only scope.
  await expect(page.getByText('invoice.pdf', { exact: true })).toHaveCount(0);
});

test('direct /upload URL redirects the viewer to the dashboard', async ({ page }) => {
  await page.goto('/upload');

  await expect(page).toHaveURL(/\/dashboard/);
});
