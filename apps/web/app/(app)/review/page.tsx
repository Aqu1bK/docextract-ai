import type { Metadata } from 'next';

import { ReviewQueueView } from '@/components/review/review-queue-view';
import { requireCapability } from '@/lib/guards';

export const metadata: Metadata = {
  title: 'Review',
};

/**
 * Review — the review queue, guarded on the capability it serves
 * (documents:view_queue: reviewer, admin).
 */
export default async function ReviewPage() {
  await requireCapability('documents:view_queue');
  return <ReviewQueueView />;
}