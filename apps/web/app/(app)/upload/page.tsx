// docextract-ai/apps/web/app/(app)/upload/page.tsx

import type { Metadata } from 'next';

import { UploadView } from '@/components/upload/upload-view';
import { requireCapability } from '@/lib/guards';

export const metadata: Metadata = {
  title: 'Upload',
};

/**
 * Upload — the intake surface, guarded on the capability it serves
 * (documents:upload: uploader, reviewer, admin).
 *
 * NOTE (Phase 11.5): only the guard wrapper is new; verify the view's
 * import path against your repo and keep the view component unchanged.
 */
export default async function UploadPage() {
  await requireCapability('documents:upload');
  return <UploadView />;
}