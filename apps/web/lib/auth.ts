// docextract-ai/apps/web/lib/auth.ts

import { cache } from 'react';
import { redirect } from 'next/navigation';

import { capabilitiesForRoles } from '@/lib/permissions';
import { env } from './env';
import { createSupabaseServerClient } from './supabase-server';

/**
 * Auth helpers — the server-side half of the session boundary.
 *
 * Login is a browser concern (lib/auth-client.ts calls Supabase
 * signInWithPassword from the form component); this module answers the
 * questions server code asks instead: "who is the current user?"
 * (getCurrentUser), "is anyone signed in at all?" (requireUser), and
 * since Phase 11.5 "what may they do?" (fetchCurrentUserRoles /
 * fetchCurrentUserCapabilities).
 *
 * `auth.getUser()` — not `getSession()` — is the verifier here: it
 * revalidates the JWT with Supabase on every call, while `getSession()`
 * only reads the stored token without checking it. The official
 * @supabase/ssr docs use getUser() in middleware and layouts precisely
 * because a middleware check that trusts an unverified token is no check.
 */

/** Shape returned by /auth/me — the backend's identity + roles + capabilities answer. */
export interface BackendMe {
  user_id: string;
  email: string;
  full_name: string | null;
  roles: string[];
  capabilities: string[];
}

/**
 * One /auth/me call per server request, however many components ask.
 *
 * `react`'s cache() dedupes within a single request pass, so the (app)
 * layout's sidebar fetch, a route guard's capability check, and the
 * dashboard's role read share one round-trip instead of three. The fetch
 * itself stays `no-store`: roles are per-request facts, and a role
 * revoked in the backend must be invisible to the very next render.
 */
const fetchBackendMe = cache(async (): Promise<BackendMe | null> => {
  const supabase = await createSupabaseServerClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (session === null) return null;

  const response = await fetch(`${env.apiBaseUrl}/auth/me`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
    cache: 'no-store',
  });
  if (!response.ok) return null;

  return (await response.json()) as BackendMe;
});

/**
 * The current user's roles from the backend (GET /auth/me).
 *
 * Called from server components only: the access token travels once,
 * server-to-server, and never reaches the browser bundle.
 */
export async function fetchCurrentUserRoles(): Promise<string[]> {
  return (await fetchBackendMe())?.roles ?? [];
}

/**
 * The current user's capabilities from the backend (GET /auth/me).
 *
 * The authoritative list for every server-side decision — route guards
 * render against exactly what the API will enforce. If the backend
 * response predates Phase 11.5 and carries no `capabilities` field, the
 * local mirror (lib/permissions.ts) derives them from `roles` so a
 * backend-first rollout never locks every page behind a redirect.
 */
export async function fetchCurrentUserCapabilities(): Promise<string[]> {
  const me = await fetchBackendMe();
  if (me === null) return [];
  if (me.capabilities !== undefined) return me.capabilities;
  return capabilitiesForRoles(me.roles);
}

/**
 * The signed-in user, or null when the session is absent/invalid.
 *
 * Returns the Supabase `User` (id + email); roles live in the backend
 * database, so pair this with fetchCurrentUserRoles when a surface needs
 * "Admin" rather than "signed in".
 */
export async function getCurrentUser() {
  const supabase = await createSupabaseServerClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();

  return user;
}

/**
 * Navigation guard for (app) layouts: redirect anonymous visitors to the
 * login page instead of rendering a shell that has no user to show.
 */
export async function requireUser() {
  const user = await getCurrentUser();
  if (user === null) redirect('/login');

  return user;
}