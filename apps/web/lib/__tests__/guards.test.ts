// docextract-ai/apps/web/lib/__tests__/guards.test.ts

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { fetchCurrentUserCapabilities, requireUser } from '@/lib/auth';
import { requireCapability } from '@/lib/guards';

/**
 * Route-guard tests (Phase 11.5): `requireCapability` authenticates,
 * then authorizes against the backend's capability list, and redirects
 * (not 403s) callers without the capability. next/navigation's
 * `redirect()` throws in a real server component; the mock preserves
 * that contract with a sentinel so the test can assert the destination.
 */

vi.mock('next/navigation', () => ({
  redirect: (url: string) => {
    throw new Error(`NEXT_REDIRECT:${url}`);
  },
}));

vi.mock('@/lib/auth', () => ({
  requireUser: vi.fn(async () => ({ email: 'jo@example.com' })),
  fetchCurrentUserCapabilities: vi.fn(),
}));

beforeEach(() => {
  vi.mocked(requireUser).mockClear();
  vi.mocked(fetchCurrentUserCapabilities).mockReset();
});

describe('requireCapability()', () => {
  it('resolves when the caller holds the capability', async () => {
    vi.mocked(fetchCurrentUserCapabilities).mockResolvedValue(['documents:upload']);
    await expect(requireCapability('documents:upload')).resolves.toBeUndefined();
  });

  it('redirects to the dashboard when the capability is missing', async () => {
    vi.mocked(fetchCurrentUserCapabilities).mockResolvedValue(['documents:view_approved']);
    await expect(requireCapability('documents:upload')).rejects.toThrow(
      'NEXT_REDIRECT:/dashboard',
    );
  });

  it('redirects when the backend answer is empty (deny by default)', async () => {
    vi.mocked(fetchCurrentUserCapabilities).mockResolvedValue([]);
    await expect(requireCapability('audit:read')).rejects.toThrow('NEXT_REDIRECT:/dashboard');
  });

  it('checks the session before the capability (identity precedes authorization)', async () => {
    vi.mocked(fetchCurrentUserCapabilities).mockResolvedValue(['documents:upload']);
    await requireCapability('documents:upload');
    expect(requireUser).toHaveBeenCalled();
  });
});
