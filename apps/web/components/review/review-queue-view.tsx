'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useReviewQueue } from '@/lib/queries';
import type { DocumentRecord } from '@/lib/api';

/**
 * ReviewQueueView — the reviewer's worklist (Phase 9D).
 *
 * The queue is the register's shape with a different WHERE clause
 * (server-side: needs_review + ready_for_review only), so the table
 * reuses the register's columns and row anatomy: file name as the link,
 * status badge, uploaded timestamp. The empty state is the queue's own
 * copy — an empty queue is the good outcome, and the words say so.
 * Pagination walks the same skip/limit pattern as the register.
 */

const PAGE_SIZE = 20;

/** The queue's two statuses share the accent tone (review is the product). */
const STATUS_LABEL: Record<string, string> = {
  needs_review: 'Needs review',
  ready_for_review: 'Ready for review',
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

/** One row of the review queue: filename link, status badge, timestamp. */
function QueueRow({ document }: { document: DocumentRecord }) {
  return (
    <TableRow className="border-b border-rule transition-colors hover:bg-paper-muted">
      <td className="max-w-[24rem] truncate px-3 py-2.5 align-middle font-mono text-xs text-ink">
        <Link
          href={`/documents/${document.id}`}
          className="underline-offset-4 hover:underline"
          title="Open review screen"
        >
          {document.file_name}
        </Link>
      </td>
      <td className="px-3 py-2.5 align-middle">
        <span className="border border-accent/30 bg-accent/10 px-2 py-0.5 text-xs font-medium text-accent">
          {STATUS_LABEL[document.status] ?? document.status}
        </span>
      </td>
      <td className="px-3 py-2.5 align-middle text-sm text-ink-muted">
        {formatTimestamp(document.created_at)}
      </td>
    </TableRow>
  );
}

export function ReviewQueueView() {
  const [skip, setSkip] = useState(0);
  const { data, isPending, isError, refetch } = useReviewQueue(skip, PAGE_SIZE);

  const total = data?.total ?? 0;
  const page = Math.floor(skip / PAGE_SIZE) + 1;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Review queue</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Documents waiting for a human decision — needs review or ready for review, newest
          first.
        </p>
      </div>

      {isError ? (
        <div className="border border-rule bg-paper p-8 text-center">
          <p className="text-sm text-ink">Could not load the review queue.</p>
          <p className="mt-1 text-xs text-ink-muted">
            The backend may be unreachable — is the API running?
          </p>
          <Button
            variant="outline"
            size="sm"
            className="mt-4"
            onClick={() => {
              void refetch();
            }}
          >
            Retry
          </Button>
        </div>
      ) : isPending ? (
        <div className="border border-rule bg-paper" aria-busy="true" aria-label="Loading review queue">
          {Array.from({ length: 5 }, (_, index) => (
            <div
              key={index}
              className="flex items-center gap-4 border-b border-rule px-3 py-2.5 last:border-b-0"
            >
              <div className="h-3 w-1/3 bg-paper-muted" />
              <div className="h-3 w-16 bg-paper-muted" />
              <div className="ml-auto h-3 w-20 bg-paper-muted" />
            </div>
          ))}
        </div>
      ) : total === 0 ? (
        <div className="border border-rule bg-paper p-8 text-center">
          <p className="text-sm text-ink">Queue clear — nothing awaits review.</p>
          <p className="mt-1 text-xs text-ink-muted">
            Documents the pipeline flags for a human decision will appear here.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-paper-muted">
                <TableHead>File</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Uploaded</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(data?.documents ?? []).map((document) => (
                <QueueRow key={document.id} document={document} />
              ))}
            </TableBody>
          </Table>

          <div className="flex items-center justify-between border border-rule bg-paper px-3 py-2">
            <p className="text-xs text-ink-muted">
              {total} document{total === 1 ? '' : 's'} — page {page} of {pageCount}
            </p>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={skip === 0}
                onClick={() => setSkip(Math.max(0, skip - PAGE_SIZE))}
              >
                Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={skip + PAGE_SIZE >= total}
                onClick={() => setSkip(skip + PAGE_SIZE)}
              >
                Next
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
