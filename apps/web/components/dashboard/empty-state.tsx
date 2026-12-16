// docextract-ai/apps/web/components/dashboard/empty-state.tsx

/**
 * EmptyState — the honest zero (Phase 11.5).
 *
 * Every surface's empty state says what is absent in that surface's own
 * words: the reviewer's empty queue is good news ("All caught up"), the
 * uploader's clear intake is a state, not an error, and the admin's
 * "no failed jobs" is the system being healthy. What this component
 * never does is render a generic "No data" — a zero the reader cannot
 * interpret is a zero the reader cannot trust.
 */
export interface EmptyStateProps {
  /** The zero's headline, in the surface's own voice. */
  title: string;
  /** One sentence of what will appear here, so "empty" reads as "not yet". */
  body?: string;
}

export function EmptyState({ title, body }: EmptyStateProps) {
  return (
    <div className="animate-fade-rise px-4 py-6">
      <p className="text-sm text-ink">{title}</p>
      {body !== undefined && <p className="mt-1 text-xs text-ink-muted">{body}</p>}
    </div>
  );
}
