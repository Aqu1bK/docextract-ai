// docextract-ai/apps/web/components/dashboard/default-table.tsx

'use client';

import Link from 'next/link';

import { EmptyState, type EmptyStateProps } from '@/components/dashboard/empty-state';

/**
 * DefaultTable — the workspace's main list (Phase 11.5).
 *
 * One table shape for every role's default surface: the admin's org
 * register, the reviewer's queue, the uploader's own documents, and the
 * viewer's approved output all render through it, because they are all
 * "rows of documents, newest first" — the rows differ, the table does
 * not. Whatever scope produced the rows happened server-side; this
 * component only renders what it was given (no client-side filtering).
 *
 * States are honest: skeleton rows in the table's real shape while
 * loading, the config's own empty-state copy when there are no rows,
 * and an error row with a retry when the fetch failed — never a blank
 * panel that could be mistaken for an empty org.
 */

export interface TableRow {
  id: string;
  filename: string;
  status: string;
  created_at: string;
}

export interface DefaultTableProps {
  title: string;
  rows: TableRow[];
  loading: boolean;
  error: boolean;
  /** Called when the error row's retry button is clicked. */
  onRetry: () => void;
  empty: EmptyStateProps;
  seeAllHref: string;
  /** How many rows the surface asked for — the skeleton's row count. */
  expectedRows?: number;
}

/**
 * Pipeline status → the design system's status token. Mono text, a
 * colored square, no pill: the register's visual grammar.
 */
const STATUS_COLORS: Record<string, string> = {
  uploaded: 'bg-rule',
  queued: 'bg-status-info',
  processing: 'bg-status-info',
  needs_review: 'bg-status-warning',
  ready_for_review: 'bg-status-warning',
  approved: 'bg-status-ok',
  rejected: 'bg-status-error',
  failed: 'bg-status-error',
  archived: 'bg-rule',
};

/** ISO timestamp → "Nov 20, 14:32" — the precision a worklist needs. */
function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function DefaultTable({
  title,
  rows,
  loading,
  error,
  onRetry,
  empty,
  seeAllHref,
  expectedRows = 5,
}: DefaultTableProps) {
  return (
    <section aria-label={title} className="border border-rule bg-paper">
      <div className="flex items-baseline justify-between border-b border-rule px-4 py-3">
        <h2 className="text-sm font-medium text-ink">{title}</h2>
        <Link href={seeAllHref} className="text-xs text-accent underline-offset-4 hover:underline">
          Open all
        </Link>
      </div>

      {loading ? (
        <div className="p-4" aria-label={`Loading ${title}`}>
          {Array.from({ length: expectedRows }, (_, index) => (
            <div key={index} className="mb-2 h-4 w-2/3 bg-paper-muted last:mb-0" aria-hidden />
          ))}
        </div>
      ) : error ? (
        <div className="px-4 py-6">
          <p className="text-sm text-ink">The list could not be loaded.</p>
          <button
            type="button"
            onClick={onRetry}
            className="mt-2 border border-rule bg-paper px-3 py-1.5 text-xs text-ink transition-colors hover:bg-paper-muted"
          >
            Try again
          </button>
        </div>
      ) : rows.length === 0 ? (
        <EmptyState title={empty.title} body={empty.body} />
      ) : (
        <ul>
          {rows.map((row) => (
            <li
              key={row.id}
              className="flex items-center justify-between gap-4 border-b border-rule px-4 py-2.5 last:border-b-0"
            >
              <Link
                href={`/documents/${row.id}`}
                className="truncate font-mono text-xs text-ink underline-offset-4 hover:underline"
                title="Open review screen"
              >
                {row.filename}
              </Link>
              <div className="flex shrink-0 items-center gap-3">
                <span className="flex items-center gap-1.5 font-mono text-[10px] text-ink-muted">
                  <span
                    aria-hidden
                    className={`size-2 ${STATUS_COLORS[row.status] ?? 'bg-rule'}`}
                  />
                  {row.status}
                </span>
                <span className="font-mono text-xs text-ink-muted">
                  {formatTimestamp(row.created_at)}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
