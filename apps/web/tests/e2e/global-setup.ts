// docextract-ai/apps/web/tests/e2e/global-setup.ts

import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';

import type { FullConfig } from '@playwright/test';

/**
 * Global setup — write the upload fixture PDF once per run.
 *
 * The fixture is the same minimal one-page PDF the demo seeder uses
 * (`scripts/seed_demo.py::_MINIMAL_PDF`): syntactically valid, zero
 * content — the viewer shows extracted fields, the bytes only need to
 * exist, upload, and hash consistently. Generated here instead of
 * committed so no binary lives in the repository.
 */
const MINIMAL_PDF = Buffer.from(
  [
    '%PDF-1.4',
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj',
    '2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj',
    '3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >> endobj',
    'xref',
    '0 4',
    '0000000000 65535 f',
    '0000000009 00000 n',
    '0000000058 00000 n',
    '0000000115 00000 n',
    'trailer << /Size 4 /Root 1 0 R >>',
    'startxref',
    '190',
    '%%EOF',
    '',
  ].join('\n'),
  'utf8',
);

export default function globalSetup(): void {
  const fixturesDir = path.join(__dirname, 'fixtures');
  mkdirSync(fixturesDir, { recursive: true });
  writeFileSync(path.join(fixturesDir, 'invoice.pdf'), MINIMAL_PDF);
  // Satisfy the FullConfig parameter convention without carrying state.
  void (null as unknown as FullConfig | null);
}
