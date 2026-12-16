// docextract-ai/apps/web/app/(app)/dashboard/page.tsx

import type { Metadata } from 'next';

import { DashboardView } from '@/components/dashboard/dashboard-view';
import { fetchCurrentUserRoles } from '@/lib/auth';

export const metadata: Metadata = {
  title: 'Dashboard',
};

/**
 * The workspace's front page (Phase 11.5).
 *
 * The page is the server half of the dashboard: it resolves the
 * caller's roles once (GET /auth/me, request-deduped with the layout's
 * read by react cache) and hands them to DashboardView, whose config
 * picks the workspace. It also relays the Users/Settings redirect
 * notice (`?notice=coming-soon`) so the dashboard — not the redirect —
 * owns the toast's lifetime.
 */
export default async function DashboardPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const userRoles = await fetchCurrentUserRoles();
  const notice = params.notice === 'coming-soon' ? ('coming-soon' as const) : undefined;

  return <DashboardView userRoles={userRoles} notice={notice} />;
}