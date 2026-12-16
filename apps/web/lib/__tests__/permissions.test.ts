// docextract-ai/apps/web/lib/__tests__/permissions.test.ts

import { describe, expect, it } from 'vitest';

import { can, capabilitiesForRoles, ROLE_CAPABILITIES } from '@/lib/permissions';

describe('can()', () => {
  it('returns true when a held role grants the capability', () => {
    expect(can(['admin'], 'documents:view_all')).toBe(true);
  });

  it('returns false when no held role grants the capability', () => {
    expect(can(['viewer'], 'documents:upload')).toBe(false);
  });

  it('is true when ANY of several roles grants the capability', () => {
    expect(can(['viewer', 'uploader'], 'documents:upload')).toBe(true);
    expect(can(['viewer', 'uploader'], 'audit:read')).toBe(false);
  });

  it('returns false for unknown roles (deny by default)', () => {
    expect(can(['does-not-exist'], 'documents:upload')).toBe(false);
  });

  it('returns false for an unknown capability', () => {
    expect(can(['admin'], 'documents:teleport')).toBe(false);
  });

  it('returns false for an empty role list', () => {
    expect(can([], 'documents:view_approved')).toBe(false);
  });

  it('returns false for the removed settings:manage capability', () => {
    // 12.6: the Settings surface is gone (ADR-008), so no role — not
    // even admin — holds its capability anymore. A granted string with
    // no route behind it would be a promise nothing keeps.
    expect(can(['admin'], 'settings:manage')).toBe(false);
  });
});

describe('capabilitiesForRoles()', () => {
  it('unions capabilities across multiple roles, sorted and deduplicated', () => {
    const union = capabilitiesForRoles(['viewer', 'uploader']);
    expect(union).toEqual(['documents:upload', 'documents:view_approved', 'documents:view_own']);
  });

  it('gives the admin every capability in the table', () => {
    const all = new Set(Object.values(ROLE_CAPABILITIES).flat());
    expect(new Set(capabilitiesForRoles(['admin']))).toEqual(all);
  });

  it('gives the viewer exactly the approved read', () => {
    expect(capabilitiesForRoles(['viewer'])).toEqual(['documents:view_approved']);
  });
});

describe('ROLE_CAPABILITIES (mirror of the backend table)', () => {
  it('matches the capability matrix (post-12.6: no settings:manage)', () => {
    expect(ROLE_CAPABILITIES.admin).toEqual([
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
    ]);
    expect(ROLE_CAPABILITIES.reviewer).toEqual([
      'documents:upload',
      'documents:view_own',
      'documents:view_queue',
      'extractions:edit',
      'documents:approve',
      'documents:reject',
      'exports:create',
    ]);
    expect(ROLE_CAPABILITIES.uploader).toEqual(['documents:upload', 'documents:view_own']);
    expect(ROLE_CAPABILITIES.viewer).toEqual(['documents:view_approved']);
  });

  it('keeps the administration capability admin-only', () => {
    // The mirror of the backend's own admin-only test: the one
    // administration gate must not leak into the working roles.
    for (const role of ['reviewer', 'uploader', 'viewer']) {
      expect(can([role], 'users:manage')).toBe(false);
    }
  });
});