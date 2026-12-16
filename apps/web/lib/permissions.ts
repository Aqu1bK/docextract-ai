// docextract-ai/apps/web/lib/permissions.ts

/**
 * The frontend capability mirror (Phase 11.5).
 *
 * This table mirrors the backend's `ROLE_CAPABILITIES` in
 * `apps/api/app/domain/enums.py` — the two must agree, and the test
 * suite pins the matrix on both sides. Why a mirror at all when
 * `/auth/me` now returns the authoritative capability list? Because
 * client components hold *roles* (the sidebar props, the dashboard's
 * `userRoles`) and must answer "can this user do X?" without a network
 * hop; server-side guards use the backend's list (see `lib/auth.ts`),
 * so the mirror only ever decides what *renders*, never what *opens*.
 *
 * Components ask `can(roles, 'documents:upload')` — never
 * `role === 'uploader'` — so adding a role (or granting a capability to
 * an existing one) is a one-line change here and in the backend table,
 * not a sweep of conditionals through the JSX.
 *
 * Since 12.6 the admin's set no longer includes `settings:manage`:
 * the Settings surface was removed (ADR-008), and a capability with no
 * route behind it is a promise nothing keeps — the mirror shrank with
 * the backend's table in the same commit.
 */

/**
 * Role name → the capabilities it grants. Keys are the plain strings the
 * backend's `GET /auth/me` returns in `roles` ("admin", "reviewer", ...).
 */
export const ROLE_CAPABILITIES: Record<string, readonly string[]> = {
  admin: [
    'documents:view_approved',
    'documents:upload',
    'documents:view_own',
    'documents:view_queue',
    'documents:view_all',
    'extractions:edit',
    'documents:approve',
    'documents:reject',
    'exports:create',
    'audit:read',
    'jobs:retry',
    'users:manage',
  ],
  reviewer: [
    'documents:upload',
    'documents:view_own',
    'documents:view_queue',
    'extractions:edit',
    'documents:approve',
    'documents:reject',
    'exports:create',
  ],
  uploader: ['documents:upload', 'documents:view_own'],
  viewer: ['documents:view_approved'],
};

/** Union of the capabilities granted by any of the given roles, sorted. */
export function capabilitiesForRoles(roles: string[]): string[] {
  const granted = new Set<string>();
  for (const role of roles) {
    for (const capability of ROLE_CAPABILITIES[role] ?? []) {
      granted.add(capability);
    }
  }
  return [...granted].sort();
}

/**
 * Can a user holding these roles do this one thing?
 *
 * True when ANY held role grants the capability (roles are additive, and
 * unknown role names grant nothing — deny by default, same as the backend).
 */
export function can(roles: string[], capability: string): boolean {
  return roles.some((role) => ROLE_CAPABILITIES[role]?.includes(capability) === true);
}