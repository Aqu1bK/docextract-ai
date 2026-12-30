// docextract-ai/apps/web/vitest.config.ts

import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { configDefaults, defineConfig } from 'vitest/config';

export default defineConfig({
  // Transforms JSX/TSX with the React automatic runtime (React 19).
  // Vitest's esbuild handles TS, but JSX wants the plugin.
  plugins: [react()],
  resolve: {
    alias: {
      // Mirror tsconfig.json's "@/*" → "./*" (paths are relative to
      // apps/web). ESM has no __dirname; the URL form is the portable
      // equivalent.
      '@': fileURLToPath(new URL('.', import.meta.url)),
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./vitest.setup.ts'],
    include: ['**/*.{test,spec}.{ts,tsx}'],
    // Keep the two runners on mutually exclusive globs: tests/e2e belongs
    // to Playwright (own config at apps/web root), and its specs crash
    // vitest at collection. configDefaults is spread because setting
    // exclude alone REPLACES vitest's built-in excludes (vitest.dev/config/
    // exclude) — dropping node_modules etc. from the run.
    exclude: [...configDefaults.exclude, 'tests/e2e/**'],
    // Coverage gate (Phase 12.1 ratchet, scope corrected 2026-12-30 —
    // see ADR-008): the thresholds are the measured floor at gate
    // introduction, rounded DOWN to the nearest 5 — they lock in
    // today's reality and only move up by a deliberate commit (see
    // CONTRIBUTING.md, "Coverage ratchet"). The v8 provider matches the
    // installed @vitest/coverage-v8.
    //
    // SCOPE: the denominator is the unit-test layer's responsibility —
    // client code under lib/ and components/. Everything else is owned
    // by other verification layers and is scoped out (each exclusion
    // says why):
    //   - Config files run at build/test time (`next build` compiles
    //     next.config.ts + postcss + fonts; Playwright reads its own
    //     config), not under unit tests. They are NOT in Vitest's
    //     default coverage excludes (vitest issue #6508), so they must
    //     be excluded by hand.
    //   - app/** Server Components, layouts, pages and route handlers
    //     are async server code Vitest cannot render (Next.js testing
    //     guide: unit-test client components, E2E the async server
    //     ones). The recruiter-flow E2E spec exercises every page:
    //     landing, login, auth callback, dashboard, register, detail,
    //     upload, correct, audit, export.
    //   - proxy.ts (middleware) runs on every E2E navigation;
    //     lib/supabase-server.ts + lib/auth.ts are the SSR auth path
    //     the login flows exercise; lib/supabase-browser.ts +
    //     lib/auth-client.ts are the browser auth singletons the login
    //     form drives; lib/fonts.ts is build-time (next/font), compiled
    //     by `next build`.
    coverage: {
      provider: 'v8',
      reporter: ['text', 'html'],
      include: ['lib/**', 'components/**'],
      exclude: [
        // build/test configuration — exercised by next build / Playwright
        'next.config.ts',
        'postcss.config.mjs',
        'playwright.config.ts',
        'vitest.config.ts',
        'vitest.setup.ts',
        // server-only runtime — owned by the Playwright E2E layer
        // (recruiter-flow.admin.spec.ts: landing -> login -> dashboard ->
        // register -> detail -> upload -> correct -> audit -> export)
        'app/**',
        'proxy.ts',
        'lib/supabase-server.ts',
        'lib/auth.ts',
        'lib/supabase-browser.ts',
        'lib/auth-client.ts',
        // build-time module (next/font) — compiled by next build
        'lib/fonts.ts',
      ],
      thresholds: {
        statements: 35,
        branches: 60,
        functions: 40,
        lines: 35,
      },
    },
    // The 9C export row imports lib/env (the download link's base URL),
    // which fails fast on missing NEXT_PUBLIC_* values: load the test
    // env the same way a Next build loads .env.local.
    env: {
      NEXT_PUBLIC_API_URL: 'http://localhost:8000/api/v1',
      NEXT_PUBLIC_SUPABASE_URL: 'https://test.supabase.co',
      NEXT_PUBLIC_SUPABASE_ANON_KEY: 'test-anon-key',
      NEXT_PUBLIC_DEMO_MODE: 'false',
    },
  },
});