// docextract-ai/apps/web/components/documents/__tests__/document-detail-view.test.tsx

import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { DocumentDetailView } from '@/components/documents/document-detail-view';

/**
 * DocumentDetailView tests — the Phase 11.7 transition contract.
 *
 * The view polls the extraction status and, when the reported status
 * crosses from a pipeline state (uploaded/queued/processing) into a
 * reviewable one (needs_review/ready_for_review), invalidates the
 * document's four read queries EXACTLY ONCE — that single sweep is what
 * makes extracted fields appear in a reviewer's open tab without a
 * manual reload. The tests pin: no sweep on mount, one sweep (four
 * invalidations) at the flip, no sweep when the status does not change,
 * and the per-status waiting copy in the fields pane (fieldsWaitCopy's
 * branches, including the honest "verdict closed" line).
 *
 * react-pdf is mocked: the dynamic PDF pane must not pull pdf.js into
 * jsdom — the view's contract under test is the invalidation sweep, not
 * the renderer.
 */

type QueryState = { data?: unknown; isPending?: boolean; isError?: boolean; refetch?: () => void };

const { state } = vi.hoisted(() => ({
  state: {
    document: {} as QueryState,
    fields: {} as QueryState,
    auditLogs: {} as QueryState,
    downloadUrl: {} as QueryState,
    extraction: {} as QueryState,
  },
}));

vi.mock('@/lib/queries', () => ({
  useDocumentDetail: () => ({ data: undefined, isPending: false, isError: false, ...state.document }),
  useDocumentFields: () => ({ data: undefined, isPending: false, isError: false, ...state.fields }),
  useAuditLogs: () => ({ data: [], isPending: false, isError: false, ...state.auditLogs }),
  useDocumentDownloadUrl: () => ({
    data: undefined,
    isPending: true,
    isError: false,
    ...state.downloadUrl,
  }),
  useExtractionStatus: () => ({
    data: undefined,
    isPending: false,
    isError: false,
    refetch: vi.fn(),
    ...state.extraction,
  }),
  useAcceptField: () => ({ isPending: false }),
  useRejectField: () => ({ isPending: false }),
  useCorrectField: () => ({ isPending: false }),
  useRevertField: () => ({ isPending: false }),
  useApproveDocument: () => ({ isPending: false }),
  useRejectDocument: () => ({ isPending: false }),
  useCreateExport: () => ({ isPending: false, mutate: vi.fn() }),
  useReextractDocument: () => ({ mutate: vi.fn(), isPending: false }),
}));

vi.mock('react-pdf', () => ({
  Document: () => null,
  Page: () => null,
  pdfjs: { version: '6.5.438', GlobalWorkerOptions: { workerSrc: '' } },
}));

const DOC_ID = '30111111-1111-1111-1111-111111111111';

const DOCUMENT = {
  id: DOC_ID,
  file_name: 'invoice-nordwind-q4.pdf',
  size_bytes: 2048,
  page_count: 1,
  status: 'processing',
};

function extraction(documentStatus: string | undefined) {
  return {
    data:
      documentStatus === undefined
        ? undefined
        : {
            document_id: DOC_ID,
            document_status: documentStatus,
            mode: 'mock',
            latest_job: null,
          },
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  } satisfies QueryState;
}

function renderView() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries');
  const view = render(
    <QueryClientProvider client={queryClient}>
      <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
    </QueryClientProvider>,
  );
  return { invalidateSpy, rerender: view.rerender };
}

function setWorld(extractionStatus: string | undefined) {
  state.document = {
    data: extractionStatus === undefined ? undefined : { ...DOCUMENT, status: extractionStatus },
    isPending: extractionStatus === undefined,
    isError: false,
  };
  state.fields = { data: [], isPending: false, isError: false };
  state.auditLogs = { data: [], isPending: false, isError: false };
  state.downloadUrl = { data: undefined, isPending: true, isError: false };
  state.extraction = extraction(extractionStatus);
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('DocumentDetailView — transition-driven invalidation (11.7)', () => {
  it('does not sweep queries on mount with a pipeline status', () => {
    setWorld('processing');
    const { invalidateSpy } = renderView();

    expect(invalidateSpy).not.toHaveBeenCalled();
  });

  it('invalidates the four reads exactly once when status crosses into reviewable', async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries');
    const view = render(
      <QueryClientProvider client={queryClient}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );

    setWorld('needs_review');
    view.rerender(
      <QueryClientProvider client={queryClient}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalledTimes(4);
    });
    const sweptKeys = invalidateSpy.mock.calls.map(
      (call) => (call[0] as { queryKey: string[] }).queryKey[0],
    );
    expect(sweptKeys).toEqual(['document-fields', 'document', 'audit-logs', 'exports']);
  });

  it('keeps the same QueryClient across rerenders and does not sweep again without a transition', async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries');

    // Initialize the world BEFORE mounting — a stale extraction status
    // from a previous test would sweep on mount (the undefined→reviewable
    // race branch) and pollute this test's count.
    setWorld('processing');
    const view = render(
      <QueryClientProvider client={queryClient}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );

    setWorld('processing');
    view.rerender(
      <QueryClientProvider client={queryClient}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );
    setWorld('needs_review');
    view.rerender(
      <QueryClientProvider client={queryClient}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );
    // Same status again: no transition, no sweep.
    view.rerender(
      <QueryClientProvider client={queryClient}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalledTimes(4);
    });
  });

  it('sweeps once when the first poll lands directly in reviewable with empty fields (undefined→reviewable race)', () => {
    // Fast extraction: the FIRST status observation is already reviewable
    // (no pipeline→reviewable flip), and the fields query is still empty
    // from its mount fetch. The sweep must fire once here — then stop.
    setWorld('needs_review');
    const { invalidateSpy } = renderView();

    expect(invalidateSpy).toHaveBeenCalledTimes(4);
  });

  it('does not re-sweep while a reviewable document legitimately has no fields', () => {
    setWorld('needs_review');
    const { invalidateSpy, rerender } = renderView();

    rerender(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );

    expect(invalidateSpy).toHaveBeenCalledTimes(4);
  });
});

describe('DocumentDetailView — fields pane waiting copy (fieldsWaitCopy branches)', () => {
  it.each([
    ['processing', 'Extraction in progress — fields land here when it completes.'],
    ['queued', 'Extraction in progress — fields land here when it completes.'],
    ['needs_review', 'Review the extracted fields below.'],
    ['ready_for_review', 'Review the extracted fields below.'],
    ['approved', 'The review verdict is closed.'],
    ['failed', 'The review verdict is closed.'],
  ])('shows the %s copy', (status, expectedCopy) => {
    setWorld(status);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );

    expect(screen.getByText(expectedCopy)).toBeInTheDocument();
  });

  it('shows the loading copy while nothing has resolved yet', () => {
    setWorld(undefined);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <DocumentDetailView documentId={DOC_ID} userRoles={['reviewer']} />
      </QueryClientProvider>,
    );

    // The phrase appears in both the header and the fields pane while
    // everything is pending — assert at least the fields pane copy shows.
    expect(screen.getAllByText('Loading document…').length).toBeGreaterThanOrEqual(1);
  });
});
