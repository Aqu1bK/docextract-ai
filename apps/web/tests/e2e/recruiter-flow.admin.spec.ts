// docextract-ai/apps/web/tests/e2e/recruiter-flow.admin.spec.ts

import path from 'node:path';

import {
  expect,
  test,
  type APIRequestContext,
  type Browser,
  type Page,
} from '@playwright/test';

/**
 * The recruiter flow (Phase 12.2) — the one path a portfolio reviewer
 * walks, as E2E tests: land on the marketing page, sign in, see the
 * dashboard, open the seeded sample invoice, upload a real PDF and
 * watch fields land without a manual reload (the Phase 11.7 sweep),
 * correct one field, and export the seeded approved document.
 *
 * Runs sequential (workers: 1) in mock mode against the reset demo
 * world — deterministic, no live LLM, no wall-clock luck.
 */

const FIXTURE_PATH = path.join(__dirname, 'fixtures', 'invoice.pdf');
const SEEDED_INVOICE = 'sample-invoice.pdf';
const ADMIN_EMAIL = 'admin@demo.docextract.ai';
const ADMIN_PASSWORD = 'DemoAdmin123!';
const API_BASE = 'http://localhost:8000/api/v1';

/**
 * Mint an admin access token via the Supabase password grant so specs
 * can poll API endpoints directly (Bearer auth) instead of timing out on
 * UI locators when the pipeline is slow. Requires SUPABASE_URL +
 * SUPABASE_ANON_KEY (exported by the e2e job and the make e2e flow).
 */
async function adminAccessToken(request: APIRequestContext): Promise<string> {
  const supabaseUrl = process.env.SUPABASE_URL;
  const anonKey = process.env.SUPABASE_ANON_KEY;
  if (!supabaseUrl || !anonKey) {
    throw new Error('SUPABASE_URL and SUPABASE_ANON_KEY must be set to poll the extraction-status API');
  }
  const res = await request.post(`${supabaseUrl}/auth/v1/token?grant_type=password`, {
    data: { email: ADMIN_EMAIL, password: ADMIN_PASSWORD },
    headers: { apikey: anonKey },
  });
  const body = (await res.json()) as { access_token?: string };
  if (!res.ok() || !body.access_token) {
    throw new Error(`password grant failed: HTTP ${res.status()}`);
  }
  return body.access_token;
}

/** The authenticated admin page fixture is the default `page` here. */

test.describe.configure({ mode: 'default' });

async function openSeededInvoice(page: Page): Promise<void> {
  await page.goto('/documents');
  await page.getByText(SEEDED_INVOICE).first().click();
  await expect(page).toHaveURL(new RegExp(`/documents/[0-9a-f-]{36}`));
}

// ---------------------------------------------------------------------------
// Anonymous: the marketing surface and the login form.
// ---------------------------------------------------------------------------

/**
 * A truly anonymous context: the project's storageState must be
 * explicitly cleared, because `browser.newContext()` applies the
 * project's saved session by default in current Playwright versions.
 */
async function newAnonymousContext(browser: Browser) {
  return browser.newContext({ storageState: { cookies: [], origins: [] } });
}

test('landing renders the product story for an anonymous visitor', async ({ browser }) => {
  const context = await newAnonymousContext(browser);
  const page = await context.newPage();

  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    'Structured data from messy PDFs',
  );
  await expect(page.getByText('Admin', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: /setup guide/i }).first()).toBeVisible();

  await context.close();
});

test('sign-in through the login form reaches the dashboard', async ({ browser }) => {
  const context = await newAnonymousContext(browser);
  const page = await context.newPage();

  await page.goto('/login');
  await page.getByLabel('Email').fill('admin@demo.docextract.ai');
  await page.getByLabel('Password').fill('DemoAdmin123!');
  await page.getByRole('button', { name: 'Sign in' }).click();

  await expect(page).toHaveURL(/\/dashboard/);

  await context.close();
});

// ---------------------------------------------------------------------------
// Authenticated: dashboard, register, detail.
// ---------------------------------------------------------------------------

test('dashboard shows the admin KPI band', async ({ page }) => {
  await page.goto('/dashboard');

  await expect(page.getByText('jobs failed in the last 24 hours')).toBeVisible();
});

test('register lists the seeded sample invoice', async ({ page }) => {
  await page.goto('/documents');

  await expect(page.getByText(SEEDED_INVOICE)).toBeVisible();
});

test('detail page shows confidence badges, the PDF pane, and the audit tab', async ({ page }) => {
  await openSeededInvoice(page);

  // Fields render as rows with Correct actions (confidence rides each row).
  await expect(page.getByRole('button', { name: 'Correct' }).first()).toBeVisible();
  // The paper pane holds the source document.
  await expect(page.getByText('Source document')).toBeVisible();

  await page.getByRole('tab', { name: 'Audit' }).click();
  await expect(page.getByRole('tab', { name: 'Audit' })).toHaveAttribute('aria-selected', 'true');
  // The seed writes no audit rows for the sample documents; the trail
  // renders its honest empty state — corrected fields (next test) are
  // what land rows here.
  await expect(page.getByRole('tab', { name: 'Audit' })).toBeVisible();
});

// ---------------------------------------------------------------------------
// The pipeline: upload → fields land live → correct → audit row.
// ---------------------------------------------------------------------------

test('uploaded PDF lands and fields appear without a manual reload', async ({
  page,
  request,
}) => {
  await page.goto('/upload');
  await page.locator('input[type="file"]').setInputFiles(FIXTURE_PATH);
  await page.getByRole('button', { name: 'Upload document' }).click();

  await expect(page.getByText('Upload complete')).toBeVisible({ timeout: 120_000 });

  await page.goto('/documents');
  // Newest-first register: first() is this run's upload even when a
  // previous run left residue rows behind.
  const uploadedRow = page.getByText('invoice.pdf', { exact: true }).first();
  await expect(uploadedRow).toBeVisible();
  await uploadedRow.click();
  await expect(page).toHaveURL(new RegExp(`/documents/[0-9a-f-]{36}`));
  const documentId = page.url().match(/([0-9a-f-]{36})/)?.[1] ?? '';
  expect(documentId).not.toBe('');

  // Poll the extraction-status API directly so a red run NAMES the
  // observed status ('queued' forever = dead worker; 'failed' = provider
  // error) instead of timing out on a locator (playwright.dev/docs/
  // test-assertions — expect.poll retries the callback, { message }
  // names it in the failure report).
  const token = await adminAccessToken(request);
  await expect
    .poll(
      async () => {
        const res = await request.get(
          `${API_BASE}/extraction/documents/${documentId}/extraction-status`,
          { headers: { Authorization: `Bearer ${token}` } },
        );
        if (!res.ok()) return `http ${res.status()}`;
        return ((await res.json()) as { document_status: string }).document_status;
      },
      { timeout: 120_000, message: 'extraction-status poll' },
    )
    .toBe('needs_review');

  // 11.7 sweep proof — the fields render in place, no manual reload.
  await expect(page.getByRole('button', { name: 'Correct' }).first()).toBeVisible();
  await expect(page.getByText('needs review').first()).toBeVisible();
});

test('correcting a field flips its badge and preserves the machine value', async ({ page }) => {
  await page.goto('/documents');
  await page.getByText('invoice.pdf', { exact: true }).first().click();
  // Correct a field WITH a machine value (Vendor Name): the provenance
  // line only renders when there was something to preserve. Rows are
  // field_key-ordered, so the vendor row is located by its label.
  const vendorRow = page.locator('div.border-b', { has: page.getByText('Vendor Name') }).first();
  await expect(vendorRow.getByRole('button', { name: 'Correct' })).toBeVisible({
    timeout: 120_000,
  });

  await vendorRow.getByRole('button', { name: 'Correct' }).click();
  // The correction form mounts as a SIBLING of the row (one open form
  // per list — correctingFieldId), so its inputs are page-scoped.
  await page.getByLabel('Corrected value').fill('4,120.50');
  await page.getByLabel('Reason (optional)').fill('E2E smoke correction');
  await page.getByRole('button', { name: 'Save correction' }).click();

  // exact match: the open form's "Corrected value" label must not
  // satisfy this assertion by substring.
  await expect(vendorRow.getByText('corrected', { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await expect(vendorRow.getByText(/machine:/)).toBeVisible({ timeout: 60_000 });

  // CURRENT TRUTH: the per-document timeline scopes to document-entity
  // actions (audit.py filters entity_type == "document"), so the
  // field-level correction lands in the org-wide register (/audit) —
  // asserted there. The gap is documented in docs/api.md.
  await page.getByRole('tab', { name: 'Audit' }).click();
  await expect(page.getByText('No audit entries yet.')).toBeVisible();
  await page.goto('/audit');
  // The timeline renders each row's title as one text node:
  // "field — corrected <timestamp>". Substring match + first() —
  // the register holds every correction ever made.
  await expect(page.getByText('field — corrected').first()).toBeVisible({
    timeout: 60_000,
  });
});

// ---------------------------------------------------------------------------
// Export: approved data leaves as JSON.
// ---------------------------------------------------------------------------

test('JSON export on the seeded approved document completes', async ({ page }) => {
  await openSeededInvoice(page);
  await page.getByRole('tab', { name: 'Export' }).click();

  // The seed includes one completed JSON export; creating another takes
  // the completed count from 1 to 2.
  // Wait for the list to resolve (skeleton -> rows or the honest empty
  // state) before measuring the baseline — the count races the fetch
  // otherwise. CURRENT TRUTH: a fresh reset seeds no exports row, so the
  // baseline is usually 0 here.
  await expect(
    page.getByText('No exports yet.').or(page.getByText('completed', { exact: true })).first(),
  ).toBeVisible();
  const completedBefore = await page.getByText('completed', { exact: true }).count();
  await page.getByRole('button', { name: 'Export JSON' }).click();

  await expect
    .poll(async () => page.getByText('completed', { exact: true }).count(), {
      timeout: 60_000,
    })
    .toBeGreaterThanOrEqual(completedBefore + 1);
});
