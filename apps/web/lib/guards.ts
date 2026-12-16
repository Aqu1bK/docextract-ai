// docextract-ai/apps/web/lib/guards.ts

import { redirect } from 'next/navigation';

import { fetchCurrentUserCapabilities, requireUser } from '@/lib/auth';

/**
 * Authorization guard for (app) pages (Phase 11.5).
 *
 * The division of labor is deliberate: middleware (proxy.ts) handles
 * *authentication* — is anyone signed in? — and server components handle
 * *authorization* — may this person see this surface? Pages that serve a
 * job function call `requireCapability` with that function's capability;
 * a caller without it is redirected to their dashboard instead of being
 * shown a 403 they cannot act on.
 *
 * This guard is UX, not security: the redirect spares an unauthorized
 * visitor an error page, but every page's data still comes from backend
 * endpoints that enforce the same capability server-side (OWASP A01 —
 * a client-side check is bypassable by definition).
 *
 * Usage in a page server component:
 *
 *   export default async function UploadPage() {
 *     await requireCapability('documents:upload');
 *     return <UploadView />;
 *   }
 */
export async function requireCapability(capability: string): Promise<void> {
  await requireUser();
  const capabilities = await fetchCurrentUserCapabilities();
  if (!capabilities.includes(capability)) redirect('/dashboard');
}
