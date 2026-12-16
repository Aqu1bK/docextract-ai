// docextract-ai/apps/web/components/admin/failed-jobs-panel.tsx

'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { EmptyState } from '@/components/dashboard/empty-state';
import { useFailedJobs, useRetryJob } from '@/lib/queries';

/**
 * FailedJobsPanel — the admin's triage surface (Phase 11.5).
 *
 * The panel the admin's KPI band points at: every extraction job
 * currently in the failed state, its error code, and a retry that
 * resets the job (and its document) to pending. It is rendered only
 * for callers holding `jobs:retry` — the dashboard's hide pattern — so
 * the zero state is the only state in which "retry" is unavailable,
 * and that unavailability is a *state* (nothing failed), which is
 * exactly what a disabled button is for: the retry-per-job buttons are
 * hidden-by-absence, the rows themselves are the affordance.
 *
 * The toast is aria-live: the outcome of an action that changed server
 * state must be announced, not just visually flashed.
 */

/** Toast copy per the Phase 11.5 microcopy contract. */
const RETRY_SUCCESS_TOAST = 'Job requeued — processing will restart shortly';
const TOAST_VISIBLE_MS = 4000;

/** ISO timestamp → "Nov 20, 14:32" — the same precision the register uses. */
function formatTimestamp(iso: string | null): string {
  if (iso === null) return '—';
  const date = new Date(iso);
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function FailedJobsPanel() {
  const failedJobs = useFailedJobs();
  const retryJob = useRetryJob();
  const [toast, setToast] = useState<string | null>(null);

  // Auto-dismiss the toast; the timer resets whenever a new one lands.
  useEffect(() => {
    if (toast === null) return;
    const timer = setTimeout(() => setToast(null), TOAST_VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [toast]);

  const jobs = failedJobs.data?.jobs ?? [];

  return (
    <section aria-label="Failed jobs" className="border border-rule bg-paper">
      <div className="flex items-baseline justify-between border-b border-rule px-4 py-3">
        <h2 className="text-sm font-medium text-ink">Failed jobs</h2>
        <span className="font-mono text-xs text-ink-muted">{failedJobs.data?.total ?? '—'}</span>
      </div>

      {failedJobs.isPending ? (
        <div className="p-4" aria-label="Loading failed jobs">
          {Array.from({ length: 3 }, (_, index) => (
            <div key={index} className="mb-2 h-4 w-2/3 bg-paper-muted last:mb-0" aria-hidden />
          ))}
        </div>
      ) : failedJobs.isError ? (
        <div className="px-4 py-6">
          <p className="text-sm text-ink">Failed jobs could not be loaded.</p>
          <button
            type="button"
            onClick={() => failedJobs.refetch()}
            className="mt-2 border border-rule bg-paper px-3 py-1.5 text-xs text-ink transition-colors hover:bg-paper-muted"
          >
            Try again
          </button>
        </div>
      ) : jobs.length === 0 ? (
        <EmptyState
          title="System healthy — no failed jobs"
          body="Failed extraction jobs will appear here with a retry action."
        />
      ) : (
        <ul>
          {jobs.map((job) => (
            <li
              key={job.id}
              className="flex items-center justify-between gap-4 border-b border-rule px-4 py-2.5 last:border-b-0"
            >
              <div className="min-w-0">
                <Link
                  href={`/documents/${job.document_id}`}
                  className="truncate font-mono text-xs text-ink underline-offset-4 hover:underline"
                  title="Open the failed job's document"
                >
                  {job.document_id}
                </Link>
                <p className="mt-0.5 truncate font-mono text-[10px] text-ink-muted">
                  {job.error_code ?? 'UNKNOWN'} · attempts {job.attempts}/{job.max_attempts} ·{' '}
                  {formatTimestamp(job.failed_at)}
                </p>
              </div>
              <button
                type="button"
                disabled={retryJob.isPending}
                onClick={() =>
                  retryJob.mutate(job.id, { onSuccess: () => setToast(RETRY_SUCCESS_TOAST) })
                }
                className="shrink-0 border border-rule bg-paper px-3 py-1.5 text-xs text-ink transition-colors hover:bg-paper-muted disabled:cursor-not-allowed disabled:text-ink-muted disabled:hover:bg-paper"
              >
                {retryJob.isPending ? 'Retrying…' : 'Retry'}
              </button>
            </li>
          ))}
        </ul>
      )}

      {toast !== null && (
        <p
          role="status"
          aria-live="polite"
          className="animate-fade-rise border-t border-rule bg-paper-muted px-4 py-2 text-xs text-ink"
        >
          {toast}
        </p>
      )}
    </section>
  );
}
