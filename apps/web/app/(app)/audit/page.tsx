import type { Metadata } from 'next';

import { AuditTrailView } from '@/components/audit/audit-trail-view';
import { requireCapability } from '@/lib/guards';

export const metadata: Metadata = {
  title: 'Audit',
};

/**
 * Audit — the org-wide trail, guarded on the capability it serves
 * (audit:read: admin only, per the Phase 11.5 access decision).
 */
export default async function AuditPage() {
  await requireCapability('audit:read');
  return <AuditTrailView />;
}