// docextract-ai/apps/web/components/documents/document-detail-view.tsx

'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';

import { AuditTimeline } from '@/components/audit/audit-timeline';
import { DocumentActions } from '@/components/review/document-actions';
import { FieldList } from '@/components/review/field-list';
import { ExportPanel } from '@/components/export/export-panel';
import { JobStatusTab } from '@/components/jobs/job-status-tab';
import dynamic from 'next/dynamic';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { formatBytes } from '@/components/documents/document-row';
import {
  useAuditLogs,
  useDocumentDetail,
  useDocumentFields,
  useExtractionStatus,
} from '@/lib/queries';
import { useQueryClient } from '@tanstack/react-query';
import { useDocumentDownloadUrl } from '@/lib/queries';

/**
 * DocumentDetailView — the review surface, one screen, four tabs.
 *
 * Layout: the document's own paper on the left (the PDF the machine
 * read), the human's work on the right — a tab strip switching between
 * Fields (the review queue's verdicts), Audit (the append-only trail),
 * Export (approved data out), and Job (the pipeline's own status). The
 * tab strip is the deliberate design: a reviewer's attention moves
 * between the document and exactly one working surface at a time, so
 * the two-column frame holds paper still and changes the work pane.
 *
 * The PDF's source URL is the one thing the backend does not serve on
 * the documents router: it is fetched through a query hook (a signed
 * read) so the viewer re-renders when a refreshed URL arrives. Until
 * then the pane holds its loading frame.
 *
 * Phase 11.7 adds transition-driven invalidation: the status poll (the
 * Job tab's own `useExtractionStatus`) keeps ticking while the document
 * is mid-pipeline, and when the reported status crosses from a pipeline
 * state into a reviewable one — the moment extraction's facts land —
 * the view invalidates the document's fields, document, audit, and
 * export queries once. The fields query itself is NOT a poll: it fetches
 * at mount and after that only when this transition (or a mutation)
 * says the facts changed, so a reviewer's open tab costs one poll, not
 * two.
 */

const PdfViewer = dynamic(
  () => import('@/components/pdf/pdf-viewer').then((m) => m.PdfViewer),
  {
    ssr: false,
    loading: () => <div className="h-96 border border-rule bg-paper-muted" aria-busy="true" />,
  },
);


const TABS = [
  { key: 'fields', label: 'Fields' },
  { key: 'audit', label: 'Audit' },
  { key: 'export', label: 'Export' },
  { key: 'job', label: 'Job' },
] as const;

type TabKey = (typeof TABS)[number]['key'];

/** Statuses the pipeline occupies before review (or terminal failure). */
const PIPELINE_STATUSES = ['uploaded', 'queued', 'processing'] as const;

/** Statuses under which the fields may be worked (the backend's pair). */
const REVIEWABLE_STATUSES = ['needs_review', 'ready_for_review'] as const;

/**
 * The one-sentence status copy for the fields pane's waiting state —
 * per phase, not one generic "queued" line, so a reviewer mid-pipeline
 * and a reviewer at the verdict read what is actually true.
 */
function fieldsWaitCopy(status: string | undefined): string {
  if (status === undefined) return 'Loading document…';
  if ((PIPELINE_STATUSES as readonly string[]).includes(status)) {
    return 'Extraction in progress — fields land here when it completes.';
  }
  if ((REVIEWABLE_STATUSES as readonly string[]).includes(status)) {
    return 'Review the extracted fields below.';
  }
  // approved / rejected / failed / archived: the verdict (or failure) is closed.
  return 'The review verdict is closed.';
}

export function DocumentDetailView({
  documentId,
  userRoles,
}: {
  documentId: string;
  /** The signed-in user's roles (the page resolves them once, server-side). */
  userRoles: string[];
}) {
  const [tab, setTab] = useState<TabKey>('fields');

  const document = useDocumentDetail(documentId);
  const fields = useDocumentFields(documentId);
  const auditLogs = useAuditLogs(documentId);
  const downloadUrl = useDocumentDownloadUrl(documentId);
  const extractionStatus = useExtractionStatus(documentId);
  const queryClient = useQueryClient();

  const documentStatus = extractionStatus.data?.document_status;
  const previousStatusRef = useRef<string | undefined>(undefined);
  const fieldsCount = (fields.data ?? []).length;

  // Transition-driven invalidation (11.7): when the status the poll
  // reports moves from a pipeline state into a reviewable one, the
  // pipeline has just delivered its facts — sweep the document's reads
  // once, exactly at the flip. A ref (not state) holds the prior value:
  // the comparison is this effect's own bookkeeping and must not render.
  //
  // Race guard (undefined→reviewable): a fast extraction can land the
  // FIRST poll directly in a reviewable state while the fields query is
  // still empty from its mount fetch — no pipeline→reviewable flip ever
  // fires, and without this branch the empty list would sit there until
  // a manual reload. Edge-triggered via previous !== current, so a
  // legitimately fields-less document cannot loop the invalidation.
  useEffect(() => {
    const previous = previousStatusRef.current;
    previousStatusRef.current = documentStatus;

    const enteredReviewable =
      documentStatus !== undefined &&
      previous !== documentStatus &&
      (REVIEWABLE_STATUSES as readonly string[]).includes(documentStatus);

    const crossedFromPipeline =
      previous !== undefined &&
      (PIPELINE_STATUSES as readonly string[]).includes(previous);

    const fieldsStillEmpty = fieldsCount === 0;

    if (
      enteredReviewable &&
      (crossedFromPipeline || (previous === undefined && fieldsStillEmpty))
    ) {
      void queryClient.invalidateQueries({ queryKey: ['document-fields', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['document', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['exports', documentId] });
    }
  }, [documentStatus, documentId, queryClient, fieldsCount]);

  if (document.isError) {
    return (
      <div className="border border-rule bg-paper p-8 text-center">
        <p className="text-sm text-ink">This document could not be loaded.</p>
        <Button variant="outline" size="sm" className="mt-4" asChild>
          <Link href="/documents">Back to documents</Link>
        </Button>
      </div>
    );
  }

  const doc = document.data;
  const statusForCopy = documentStatus ?? doc?.status;

  return (
    <div className="space-y-6">
      {/* Header: back to the register, then the document's identity. */}
      <div>
        <Button variant="outline" size="sm" asChild>
          <Link href="/documents">
            <ArrowLeft className="size-3.5" aria-hidden />
            Documents
          </Link>
        </Button>

        <div className="mt-3 flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h1 className="font-mono text-xl font-semibold tracking-tight text-ink">
              {doc?.file_name ?? '…'}
            </h1>
            <p className="mt-1 text-sm text-ink-muted">
              {doc !== undefined
                ? `${formatBytes(doc.size_bytes)}${doc.page_count !== null ? ` · ${doc.page_count} page${doc.page_count === 1 ? '' : 's'}` : ''} · ${doc.status.replace(/_/g, ' ')}`
                : 'Loading document…'}
            </p>
          </div>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        {/* Left: the paper itself. */}
        <div className="min-w-0">
          <div className="border border-rule bg-paper p-3">
            <p className="px-1 pb-3 text-xs font-semibold uppercase tracking-wide text-ink-muted">
              Source document
            </p>
            {downloadUrl.data !== undefined ? (
              <PdfViewer url={downloadUrl.data} />
            ) : downloadUrl.isError ? (
              <div className="border border-rule bg-paper-muted p-8 text-center">
                <p className="text-sm text-ink">The source PDF is not viewable here.</p>
                <p className="mt-1 text-xs text-ink-muted">
                  File retrieval is unavailable — the review fields below still show what the
                  machine extracted.
                </p>
              </div>
            ) : (
              <div className="h-96 bg-paper-muted" aria-busy="true" aria-label="Loading PDF" />
            )}
          </div>
        </div>

        {/* Right: the human's work pane, one tab at a time. */}
        <div className="min-w-0">
          <div role="tablist" aria-label="Document surfaces" className="flex border-b border-rule">
            {TABS.map(({ key, label }) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                onClick={() => setTab(key)}
                className={cn(
                  'border border-b-0 border-rule bg-paper px-4 py-2 text-sm transition-colors',
                  tab === key
                    ? 'font-semibold text-ink [box-shadow:inset_0_2px_0_var(--color-accent)]'
                    : 'text-ink-muted hover:text-ink',
                  tab !== key && 'mr-2',
                )}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="border border-t-0 border-rule bg-paper p-4">
            {tab === 'fields' ? (
              fields.data !== undefined && fields.data.length > 0 ? (
                <FieldList
                  fields={fields.data}
                  documentId={documentId}
                  documentStatus={statusForCopy ?? ''}
                />
              ) : (
                <p className="px-1 py-8 text-sm text-ink-muted">{fieldsWaitCopy(statusForCopy)}</p>
              )
            ) : null}
            {tab === 'audit' ? <AuditTimeline logs={auditLogs.data ?? []} /> : null}
            {tab === 'export' ? (
              <ExportPanel documentId={documentId} documentStatus={doc?.status ?? ''} />
            ) : null}
            {tab === 'job' ? (
              <JobStatusTab documentId={documentId} userRoles={userRoles} />
            ) : null}
          </div>

          {/* The document-level verdict lives below the tabs: it is the
              decision the fields' individual verdicts add up to. */}
          <div className="mt-4">
            <DocumentActions
              documentId={documentId}
              documentStatus={statusForCopy ?? ''}
              fields={fields.data ?? []}
            />
          </div>
        </div>
      </div>
    </div>
  );
}