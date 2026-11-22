'use client';

import Link from 'next/link';

import { useDocuments, useDocumentsSummary, useReviewQueue } from '@/lib/queries';

/**
 * DashboardView — the workspace's front page (Phase 9D).
 *
 * Three honest surfaces, all server-computed:
 * - a stat strip of four hairline tiles whose numbers come from
 *   useDocumentsSummary (server-side GROUP BY, one round-trip — never
 *   a client-side count over a broader feed);
 * - an "Awaiting review" panel: the queue's top rows, each linking to
 *   the document's review screen, with the queue's own empty state
 *   (NOT the register's "upload your first PDF" copy — an empty queue
 *   is good news, not a task);
 * - a "Recent documents" panel: the register's first page, linking to
 *   detail.
 *
 * Numerals render in the mono font (machine facts, not prose). Loading
 * states are skeletons in the real tile shape so the layout never
 * jumps; the stat tiles link their surface (awaiting review → /review).
 */

const DASHBOARD_PAGE_SIZE = 5;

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

/** One stat tile: mono numeral, hairline border, optional link. */
function StatTile({
  label,
  value,
  href,
}: {
  label: string;
  value: number | null;
  href?: string;
}) {
  const body = (
    <>
      <span className="font-mono text-3xl text-ink">{value ?? '—'}</span>
      <span className="mt-1 block text-xs text-ink-muted">{label}</span>
    </>
  );
  if (href !== undefined) {
    return (
      <Link
        href={href}
        className="block border border-rule bg-paper px-4 py-3 transition-colors hover:bg-paper-muted"
      >
        {body}
      </Link>
    );
  }
  return <div className="border border-rule bg-paper px-4 py-3">{body}</div>;
}

/** Four tiles in the summary's loading shape — no layout jump. */
function StatTileSkeleton() {
  return (
    <>
      {Array.from({ length: 4 }, (_, index) => (
        <div key={index} className="border border-rule bg-paper px-4 py-3" aria-hidden>
          <div className="h-8 w-10 bg-paper-muted" />
          <div className="mt-2 h-3 w-20 bg-paper-muted" />
        </div>
      ))}
    </>
  );
}

export function DashboardView() {
  const summary = useDocumentsSummary();
  const queue = useReviewQueue(0, DASHBOARD_PAGE_SIZE);
  const recent = useDocuments({ page: 1, pageSize: DASHBOARD_PAGE_SIZE });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
        <p className="mt-1 text-sm text-ink-muted">
          The workspace at a glance — pipeline load, review queue, and the latest arrivals.
        </p>
      </div>

      <div
        className="grid grid-cols-2 gap-4 lg:grid-cols-4"
        aria-busy={summary.isPending}
        aria-label="Document counts"
      >
        {summary.isPending ? (
          <StatTileSkeleton />
        ) : (
          <>
            <StatTile label="Total documents" value={summary.data?.total ?? 0} />
            <StatTile label="In pipeline" value={summary.data?.in_pipeline ?? 0} />
            <StatTile label="Awaiting review" value={summary.data?.awaiting_review ?? 0} href="/review" />
            <StatTile label="Approved" value={summary.data?.approved ?? 0} />
          </>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <section aria-label="Awaiting review" className="border border-rule bg-paper">
          <div className="flex items-baseline justify-between border-b border-rule px-4 py-3">
            <h2 className="text-sm font-medium text-ink">Awaiting review</h2>
            <Link
              href="/review"
              className="text-xs text-accent underline-offset-4 hover:underline"
            >
              Open review queue
            </Link>
          </div>
          {queue.isPending ? (
            <div className="p-4" aria-label="Loading review queue">
              {Array.from({ length: DASHBOARD_PAGE_SIZE }, (_, index) => (
                <div key={index} className="mb-2 h-4 w-2/3 bg-paper-muted last:mb-0" />
              ))}
            </div>
          ) : (queue.data?.documents.length ?? 0) === 0 ? (
            <div className="px-4 py-6">
              <p className="text-sm text-ink">Queue clear — nothing awaits review.</p>
              <p className="mt-1 text-xs text-ink-muted">
                Documents needing a human decision will appear here.
              </p>
            </div>
          ) : (
            <ul>
              {(queue.data?.documents ?? []).map((document) => (
                <li
                  key={document.id}
                  className="flex items-center justify-between gap-4 border-b border-rule px-4 py-2.5 last:border-b-0"
                >
                  <Link
                    href={`/documents/${document.id}`}
                    className="truncate font-mono text-xs text-ink underline-offset-4 hover:underline"
                    title="Open review screen"
                  >
                    {document.file_name}
                  </Link>
                  <span className="shrink-0 text-xs text-ink-muted">
                    {formatTimestamp(document.created_at)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Recent documents" className="border border-rule bg-paper">
          <div className="flex items-baseline justify-between border-b border-rule px-4 py-3">
            <h2 className="text-sm font-medium text-ink">Recent documents</h2>
            <Link
              href="/documents"
              className="text-xs text-accent underline-offset-4 hover:underline"
            >
              Open register
            </Link>
          </div>
          {recent.isPending ? (
            <div className="p-4" aria-label="Loading recent documents">
              {Array.from({ length: DASHBOARD_PAGE_SIZE }, (_, index) => (
                <div key={index} className="mb-2 h-4 w-2/3 bg-paper-muted last:mb-0" />
              ))}
            </div>
          ) : (recent.data?.items.length ?? 0) === 0 ? (
            <div className="px-4 py-6">
              <p className="text-sm text-ink">No documents yet.</p>
              <p className="mt-1 text-xs text-ink-muted">
                Upload a PDF to start the extraction pipeline —{' '}
                <Link href="/upload" className="text-accent underline-offset-4 hover:underline">
                  go to Upload
                </Link>
                .
              </p>
            </div>
          ) : (
            <ul>
              {(recent.data?.items ?? []).map((document) => (
                <li
                  key={document.id}
                  className="flex items-center justify-between gap-4 border-b border-rule px-4 py-2.5 last:border-b-0"
                >
                  <Link
                    href={`/documents/${document.id}`}
                    className="truncate font-mono text-xs text-ink underline-offset-4 hover:underline"
                    title="Open review screen"
                  >
                    {document.filename}
                  </Link>
                  <span className="shrink-0 text-xs text-ink-muted">
                    {formatTimestamp(document.created_at)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
