import type { Metadata } from 'next';

import { ExportsRegisterView } from '@/components/export/exports-register-view';
import { requireCapability } from '@/lib/guards';

export const metadata: Metadata = {
  title: 'Exports',
};

/**
 * Exports — the export register, guarded on the capability it serves
 * (exports:create: reviewer, admin).
 */
export default async function ExportsPage() {
  await requireCapability('exports:create');
  return <ExportsRegisterView />;
}