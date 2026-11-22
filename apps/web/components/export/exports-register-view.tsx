'use client';

import { Download } from 'lucide-react';
import Link from 'next/link';
import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useExportDownloadUrl, useOrgExports } from '@/lib/queries';
import type { ExportListItemRecord } from '@/lib/api';

/**
 * ExportsRegisterView — the org-wide export register (Phase 9D).
 *
 * Every export this organization has produced, across documents, with
 * the document's file name linking to its detail. The download action
 * reuses the same blob-URL path as the per-document row: the endpoint
 * authorizes with the Bearer header a plain link cannot carry, so the
 * row fetches the bytes through useExportDownloadUrl (the same hook the
 * review screen's export panel uses) and the download attribute saves
 * them. Only COMPLETED rows fetch — pending rows have no bytes and
 * failed rows never will.
 */

const PAGE_SIZE = 20;

/** ISO timestamp → "Nov 20, 14:32" — the precision a retention list needs. */
function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

/** One register row: document link, format, status, rows, dates, download. */
function RegisterRow({ row }: { row: ExportListItemRecord }) {
  const isCompleted = row.status === 'completed';
  // The hook is called with the row's own ids so each row's bytes fetch
  // exactly once; pending/failed rows pass a blank id and never fetch.
  const downloadUrl = useExportDownloadUrl(
    isCompleted ? row.document_id : '',
    isCompleted ? row.id : '',
  );

  return (
    <TableRow className="border-b border-rule transition-colors hover:bg-paper-muted">
      <td className="max-w-[20rem] truncate px-3 py-2.5 align-middle font-mono text-xs text-ink">
        <Link
          href={`/documents/${row.document_id}`}
          className="underline-offset-4 hover:underline"
          title="Open review screen"
        >
          {row.document_file_name}
        </Link>
      </td>
      <td className="px-3 py-2.5 align-middle font-mono text-xs text-ink-muted">
        {row.format}
      </td>
      <td className="px-3 py-2.5 align-middle">
        <Badge variant={row.status === 'completed' ? 'status-accepted' : 'status-rejected'}>
          {row.status}
        </Badge>
      </td>
      <td className="px-3 py-2.5 align-middle text-right text-sm text-ink-muted">
        {row.row_count !== null ? row.row_count : '—'}
      </td>
      <td className="px-3 py-2.5 align-middle text-sm text-ink-muted">
        {formatTimestamp(row.created_at)}
      </td>
      <td className="px-3 py-2.5 align-middle text-sm text-ink-muted">
        {row.expires_at !== null ? formatTimestamp(row.expires_at) : '—'}
      </td>
      <td className="px-3 py-2.5 align-middle">
        {isCompleted ? (
          downloadUrl.data !== undefined ? (
            <Button variant="outline" size="sm" asChild>
              <a href={downloadUrl.data} download>
                <Download className="size-3.5" aria-hidden />
                Download
              </a>
            </Button>
          ) : downloadUrl.isError ? (
            <span
              className="text-xs text-confidence-low"
              title="The export file could not be fetched."
            >
              unavailable
            </span>
          ) : (
            <span className="text-xs text-ink-muted" aria-busy="true">
              fetching…
            </span>
          )
        ) : row.status === 'failed' && row.error_message !== null ? (
          <span className="max-w-40 truncate text-xs text-confidence-low" title={row.error_message}>
            {row.error_message}
          </span>
        ) : (
          <span className="text-xs text-ink-muted">pending</span>
        )}
      </td>
    </TableRow>
  );
}

export function ExportsRegisterView() {
  const [skip, setSkip] = useState(0);
  const { data, isPending, isError, refetch } = useOrgExports(skip, PAGE_SIZE);

  const total = data?.length ?? 0;
  const page = Math.floor(skip / PAGE_SIZE) + 1;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Exports</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Every export this organization has produced, newest first.
        </p>
      </div>

      {isError ? (
        <div className="border border-rule bg-paper p-8 text-center">
          <p className="text-sm text-ink">Could not load exports.</p>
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
        <div className="border border-rule bg-paper" aria-busy="true" aria-label="Loading exports">
          {Array.from({ length: 5 }, (_, index) => (
            <div
              key={index}
              className="flex items-center gap-4 border-b border-rule px-3 py-2.5 last:border-b-0"
            >
              <div className="h-3 w-1/4 bg-paper-muted" />
              <div className="h-3 w-10 bg-paper-muted" />
              <div className="ml-auto h-3 w-20 bg-paper-muted" />
            </div>
          ))}
        </div>
      ) : total === 0 ? (
        <div className="border border-rule bg-paper p-8 text-center">
          <p className="text-sm text-ink">No exports yet — approve a document to export its reviewed data.</p>
          <p className="mt-1 text-xs text-ink-muted">
            Approved documents can be exported as JSON or CSV from their review screen.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-paper-muted">
                <TableHead>Document</TableHead>
                <TableHead>Format</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Rows</TableHead>
                <TableHead>Created</TableHead>
                <TableHead>Expires</TableHead>
                <TableHead>Download</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(data ?? []).map((row) => (
                <RegisterRow key={row.id} row={row} />
              ))}
            </TableBody>
          </Table>

          <div className="flex items-center justify-between border border-rule bg-paper px-3 py-2">
            <p className="text-xs text-ink-muted">
              {total} export{total === 1 ? '' : 's'} — page {page} of {pageCount}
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
