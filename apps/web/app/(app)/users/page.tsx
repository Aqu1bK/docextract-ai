// docextract-ai/apps/web/app/(app)/users/page.tsx

import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { UsersView } from '@/components/users/users-view';
import { fetchCurrentUserCapabilities, requireUser } from '@/lib/auth';

export const metadata: Metadata = {
  title: 'Users',
};

/**
 * Users — the admin's people surface (Phase 12), guarded on the
 * capability it serves (users:manage: admin only).
 *
 * The page is the server half: it resolves identity and capability
 * before any client code mounts, so a caller without the capability
 * never receives the roster request logic at all — the redirect answers
 * them server-side, and the backend enforces the same gate on every
 * /users route regardless of what a hand-crafted request tries.
 *
 * currentUserId rides along because the one rule the surface enforces
 * visually — you cannot deactivate yourself — is decided per row, and
 * the row needs to know which one is you.
 */
export default async function UsersPage() {
  const user = await requireUser();
  const capabilities = await fetchCurrentUserCapabilities();
  if (!capabilities.includes('users:manage')) redirect('/dashboard');

  return <UsersView currentUserId={user.id} />;
}