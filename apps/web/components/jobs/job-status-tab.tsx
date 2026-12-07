// docextract-ai/apps/web/components/jobs/job-status-tab.tsx

'use client';

import { useEffect, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { useExtractionStatus } from '@/lib/queries';

/**
 * JobStatusTab — the queue's window: document status + latest job.
 *
 * While the document is mid-pipeline (uploaded, queued, processing) the
 * hook polls every 3 seconds via TanStack's refetchInterval; once the
 * document reaches a terminal status the interval callback returns
 * false and polling stops — a page left open in a tab does not poll a
 * settled pipeline forever. The job rows render attempts against the
 * ceiling and the failure codes, the two facts that distinguish "slow"
 * from "stuck" from "dead".
 *
 * Vision runs are slow (minutes per attempt), so the tab also renders an
 * attempt timeline (ADR-006): when the last attempt started, when the
 * next retry is scheduled, and a live elapsed counter — the difference
 * between "looks stuck" and "visibly alive" on a multi-minute LLM call.
 * A failed job pretty-prints the worker's structured error envelope
 * when the message parses as JSON.
 */

/**
 * The latest-job facts this tab renders — a structural view of the API's
 * job row. The wire shape is owned by the API's ExtractionJobOut; the
 * two Phase 10.5 timeline fields (`last_attempt_at`, `scheduled_for`)
 * are the aliases this tab reads (ADR-006).
 */
interface LatestJobView {
  status: string;
  attempts: number;
  max_attempts: number;
  error_code: string | null;
  error_message: string | null;
  completed_at: string | null;
  /** When the latest attempt started (the job row's started_at). */
  last_attempt_at: string | null;
  /** When the next retry may run (the job row's scheduled_at). */
  scheduled_for: string | null;
}

/** Format one ISO timestamp as "HH:MM:SS UTC", or null when unparsable. */
function formatUtcTime(iso: string | null): string | null {
  if (iso === null) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return `${date.toISOString().slice(11, 19)} UTC`;
}

/** Format a duration in seconds as "Xm Ys". */
function formatDuration(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}m ${seconds}s`;
}

/**
 * A one-second ticker for "time elapsed since" counters.
 *
 * Returns null while idle (no timestamp to count from), so the interval
 * only runs while a live counter is actually on screen.
 */
function useElapsedSeconds(sinceIso: string | null): number | null {
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (sinceIso === null) return;
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [sinceIso]);

  if (sinceIso === null) return null;
  const sinceMs = new Date(sinceIso).getTime();
  if (Number.isNaN(sinceMs)) return null;
  return Math.max(0, Math.floor((nowMs - sinceMs) / 1000));
}

/**
 * The failure detail: pretty-printed JSON when the message parses as an
 * object or array (the worker's structured error envelope from ADR-006),
 * plain text otherwise. The old generic string renders unchanged.
 */
function FailureMessage({ message }: { message: string }) {
  let parsed: unknown = null;
  let isJson = false;
  try {
    parsed = JSON.parse(message);
    isJson = parsed !== null && typeof parsed === 'object';
  } catch {
    // Not valid JSON — fall through to plain-text rendering below.
  }

  if (isJson) {
    return (
      <pre className="mt-1 max-h-64 overflow-auto rounded border border-rule bg-paper-muted p-2 font-mono text-xs text-ink">
        {JSON.stringify(parsed, null, 2)}
      </pre>
    );
  }

  return <p className="text-xs text-ink-muted">{message}</p>;
}

export interface JobStatusTabProps {
  /** The document whose extraction status is shown. */
  documentId: string;
}

export function JobStatusTab({ documentId }: JobStatusTabProps) {
  const { data, isPending, isError, refetch } = useExtractionStatus(documentId);

  // Hooks stay unconditional: the ticker is fed a null timestamp while
  // the query is pending, so it ticks only once a job is on screen.
  const job = (data?.latest_job ?? null) as unknown as LatestJobView | null;
  const elapsedSeconds = useElapsedSeconds(job?.last_attempt_at ?? null);

  if (isPending) {
    return (
      <div className="border border-rule bg-paper p-4 text-sm text-ink-muted" aria-busy="true">
        Loading extraction status…
      </div>
    );
  }

  if (isError || data === undefined) {
    return (
      <div className="border border-rule bg-paper p-4">
        <p className="text-sm text-ink">Could not load the extraction status.</p>
        <p className="mt-1 text-xs text-ink-muted">The backend may be unreachable.</p>
        <button
          type="button"
          className="mt-3 border border-rule bg-paper px-2 py-1 text-sm text-ink transition-colors hover:bg-paper-muted"
          onClick={() => void refetch()}
        >
          Retry
        </button>
      </div>
    );
  }

  const isRunning = job !== null && job.status === 'running';
  const isRetryScheduled = job !== null && job.status === 'retry_scheduled';

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2">
        <span className="text-sm text-ink">Document status:</span>
        <Badge variant="outline">{data.document_status.replace(/_/g, ' ')}</Badge>
      </div>

      {job === null ? (
        <p className="text-xs text-ink-muted">
          No extraction job yet — extraction starts after the upload is confirmed.
        </p>
      ) : (
        <div className="flex flex-col gap-2 border border-rule bg-paper p-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-ink">Latest job:</span>
            <Badge variant="outline">{job.status.replace(/_/g, ' ')}</Badge>
            <span className="font-mono text-xs text-ink-muted">
              attempts {job.attempts} / {job.max_attempts}
            </span>
          </div>

          {isRetryScheduled ? (
            <p className="text-xs text-ink">
              Attempt {job.attempts} of {job.max_attempts} failed at{' '}
              {formatUtcTime(job.last_attempt_at) ?? '—'} — retrying at{' '}
              {formatUtcTime(job.scheduled_for) ?? '—'}
            </p>
          ) : null}
          {isRunning ? (
            <p className="text-xs text-ink">
              Attempt {job.attempts} of {job.max_attempts} started at{' '}
              {formatUtcTime(job.last_attempt_at) ?? '—'}
            </p>
          ) : null}
          {(isRunning || isRetryScheduled) && elapsedSeconds !== null ? (
            <p className="font-mono text-xs text-ink-muted">
              Time elapsed since last attempt: {formatDuration(elapsedSeconds)}
            </p>
          ) : null}

          {job.error_code !== null ? (
            <p className="font-mono text-xs text-confidence-low">{job.error_code}</p>
          ) : null}
          {job.error_message !== null ? <FailureMessage message={job.error_message} /> : null}

          <p className="text-xs text-ink-muted">
            {job.status === 'succeeded' || job.completed_at !== null
              ? "The run that produced this document's data."
              : 'This tab refreshes every few seconds until the pipeline settles.'}
          </p>
        </div>
      )}
    </div>
  );
}
