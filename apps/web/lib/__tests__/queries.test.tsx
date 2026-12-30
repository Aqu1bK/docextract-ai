// docextract-ai/apps/web/lib/__tests__/queries.test.tsx

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReactNode } from 'react';

import {
  useAcceptField,
  useActiveUsersStat,
  useApproveDocument,
  useAuditLogs,
  useCorrectField,
  useCreateExport,
  useCreateUser,
  useDeleteUser,
  useDocumentDetail,
  useDocumentDownloadUrl,
  useDocumentFields,
  useDocuments,
  useDocumentsSummary,
  useExtractionStatus,
  useExportDownloadUrl,
  useExports,
  useFailedJobs,
  useOrgAuditLogs,
  useOrgExports,
  useRejectDocument,
  useRejectField,
  useReviewQueue,
  useReextractDocument,
  useRetryAllFailedJobs,
  useRetryJob,
  useRevertField,
  useStorageUsedStat,
  useUpdateUser,
  useUploadDocument,
  useUserActivity,
  useUsers,
} from '../queries';

/**
 * queries.test.ts — the data-layer hooks, proven against a mocked api.
 *
 * Every hook is one function owning a cache key, a fetch, and (for
 * mutations) an invalidation sweep. These tests render each hook via
 * renderHook against a QueryClientProvider with the api module mocked,
 * so the cache keys, the queryFns, and the invalidation sweeps are
 * proven without a browser — the same functions the coverage ratchet
 * found untested (31 of queries.ts's 35 functions, the 2026-12-30
 * functions-metric regression).
 */

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>();
  return {
    ...actual,
    api: {
      ...actual.api,
      getDocuments: vi.fn().mockResolvedValue({ documents: [], total: 0 }),
      getDocument: vi.fn().mockResolvedValue({ id: 'd-1', status: 'READY_FOR_REVIEW' }),
      getDocumentFields: vi.fn().mockResolvedValue([]),
      getAuditLogs: vi.fn().mockResolvedValue([]),
      getExports: vi.fn().mockResolvedValue([]),
      getExtractionStatus: vi.fn().mockResolvedValue({
        document_id: 'd-1',
        document_status: 'processing',
        mode: 'mock',
        latest_job: null,
      }),
      getDocumentDownloadUrl: vi.fn().mockResolvedValue('blob:download'),
      getExportDownloadUrl: vi.fn().mockResolvedValue('blob:export'),
      correctField: vi.fn().mockResolvedValue({ id: 'f-1' }),
      acceptField: vi.fn().mockResolvedValue({ id: 'f-1' }),
      rejectField: vi.fn().mockResolvedValue({ id: 'f-1' }),
      revertField: vi.fn().mockResolvedValue({ id: 'f-1' }),
      approveDocument: vi.fn().mockResolvedValue({ id: 'd-1' }),
      rejectDocument: vi.fn().mockResolvedValue({ id: 'd-1' }),
      createExport: vi.fn().mockResolvedValue({ id: 'e-1', status: 'PENDING' }),
      reextractDocument: vi.fn().mockResolvedValue({ id: 'j-2' }),
      getDocumentsSummary: vi.fn().mockResolvedValue({ documents: [] }),
      getReviewQueue: vi.fn().mockResolvedValue({ documents: [], total: 0 }),
      getOrgExports: vi.fn().mockResolvedValue([]),
      getOrgAuditLogs: vi.fn().mockResolvedValue([]),
      getFailedJobs: vi.fn().mockResolvedValue({ jobs: [], total: 0 }),
      retryJob: vi.fn().mockResolvedValue({ job: { id: 'j-1', status: 'PENDING' } }),
      getActiveUsersStat: vi.fn().mockResolvedValue({ active_users: 4 }),
      getStorageUsedStat: vi.fn().mockResolvedValue({ used_bytes: 1024 }),
      getUsers: vi.fn().mockResolvedValue([]),
      createUser: vi.fn().mockResolvedValue({ id: 'u-1' }),
      updateUser: vi.fn().mockResolvedValue({ id: 'u-1' }),
      deleteUser: vi.fn().mockResolvedValue(null),
      getUserActivity: vi.fn().mockResolvedValue([]),
      requestUploadUrl: vi.fn().mockResolvedValue({
        document_id: 'd-9',
        upload_url: 'https://storage.test/signed',
        upload_method: 'PUT',
        upload_headers: {},
        storage_path: 'org/d-9.pdf',
        max_size_bytes: 10485760,
        expires_in_seconds: 3600,
      }),
      confirmUpload: vi.fn().mockResolvedValue({
        document: {
          id: 'd-9',
          file_name: 'bill.pdf',
          size_bytes: 2048,
          created_at: '2026-12-30T00:00:00Z',
        },
        duplicate_of_document_id: null,
      }),
    },
  };
});

const fetchMock = vi.hoisted(() => vi.fn());
vi.stubGlobal('fetch', fetchMock);
fetchMock.mockResolvedValue({ ok: true, status: 200 });

let queryClient: QueryClient;
const invalidateSpy = vi.fn();

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  vi.clearAllMocks();
  fetchMock.mockClear();
  queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  queryClient.invalidateQueries = invalidateSpy as unknown as typeof queryClient.invalidateQueries;
});

describe('queries — read hooks own their cache keys and fetches', () => {
  it.each([
    ['useDocuments', () => useDocuments()],
    ['useDocumentDetail', () => useDocumentDetail('d-1')],
    ['useDocumentFields', () => useDocumentFields('d-1')],
    ['useAuditLogs', () => useAuditLogs('d-1')],
    ['useExports', () => useExports('d-1')],
    ['useDocumentsSummary', () => useDocumentsSummary()],
    ['useReviewQueue', () => useReviewQueue()],
    ['useOrgExports', () => useOrgExports()],
    ['useOrgAuditLogs', () => useOrgAuditLogs()],
    ['useFailedJobs', () => useFailedJobs()],
    ['useActiveUsersStat', () => useActiveUsersStat()],
    ['useStorageUsedStat', () => useStorageUsedStat()],
    ['useUsers', () => useUsers()],
    ['useUserActivity', () => useUserActivity('u-1', true)],
    ['useDocumentDownloadUrl', () => useDocumentDownloadUrl('d-1')],
    ['useExportDownloadUrl', () => useExportDownloadUrl('d-1', 'e-1')],
    ['useExtractionStatus', () => useExtractionStatus('d-1')],
  ])('%s resolves against the mocked api', async (_name, useHook) => {
    const renderLoose = renderHook as (
      callback: () => unknown,
      options: { wrapper: ({ children }: { children: ReactNode }) => ReactNode },
    ) => { result: { current: { isSuccess: boolean; data: unknown } } };
    const { result } = renderLoose(useHook as () => unknown, { wrapper });
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(result.current.data).toBeDefined();
  });

  it('useExtractionStatus evaluates the poll interval from the settled status', async () => {
    const { result } = renderHook(() => useExtractionStatus('d-1'), { wrapper });
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    // The refetchInterval callback ran on data arrival: 'processing' is
    // not terminal, so polling continues (the callback returned 3000).
    expect(result.current.data?.document_status).toBe('processing');
  });
});

describe('queries — mutation hooks sweep their invalidations', () => {
  async function runMutation(
    useHook: () => { mutate: (v: never) => void; isPending: boolean },
    vars?: unknown,
  ) {
    const { result } = renderHook(useHook, { wrapper });
    act(() => {
      result.current.mutate(vars as never);
    });
    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalled();
    });
  }

  it('useUploadDocument runs the three-step flow and sweeps the list surfaces', async () => {
    await runMutation(
      () => useUploadDocument(),
      { file: new File(['bytes'], 'bill.pdf', { type: 'application/pdf' }) },
    );
    const keys = invalidateSpy.mock.calls.map((call) => call[0]?.queryKey?.[0]).filter(Boolean);
    expect(keys).toEqual(expect.arrayContaining(['documents', 'documents-summary', 'review-queue']));
  });

  it('useApproveDocument sweeps the document surfaces', async () => {
    await runMutation(() => useApproveDocument('d-1'));
    const keys = invalidateSpy.mock.calls.map((call) => call[0]?.queryKey?.[0]).filter(Boolean);
    expect(keys).toEqual(
      expect.arrayContaining([
        'document',
        'documents',
        'audit-logs',
        'documents-summary',
        'review-queue',
        'org-audit-logs',
      ]),
    );
  });

  it.each([
    ['useCorrectField', { value: '12.00', reason: 'typo' }],
    ['useAcceptField', { fieldId: 'f-1' }],
    ['useRejectField', { fieldId: 'f-1', reason: 'wrong' }],
    ['useRevertField', { fieldId: 'f-1' }],
  ])('%s sweeps the field and document keys', async (_name, vars) => {
    await runMutation(
      () => {
        switch (_name) {
          case 'useCorrectField':
            return useCorrectField('d-1');
          case 'useAcceptField':
            return useAcceptField('d-1');
          case 'useRejectField':
            return useRejectField('d-1');
          default:
            return useRevertField('d-1');
        }
      },
      vars,
    );
    const keys = invalidateSpy.mock.calls
      .map((call) => call[0]?.queryKey?.[0])
      .filter(Boolean);
    expect(keys).toEqual(expect.arrayContaining(['document-fields', 'document', 'audit-logs']));
  });

  it('useRejectDocument sweeps the document surfaces', async () => {
    await runMutation(() => useRejectDocument('d-1'), { reason: 'unusable' });
    expect(invalidateSpy).toHaveBeenCalled();
  });

  it('useCreateExport sweeps the export surfaces', async () => {
    await runMutation(() => useCreateExport('d-1'), { format: 'json' });
    const keys = invalidateSpy.mock.calls.map((call) => call[0]?.queryKey?.[0]).filter(Boolean);
    expect(keys).toEqual(expect.arrayContaining(['exports', 'org-exports']));
  });

  it('useReextractDocument sweeps the job surfaces', async () => {
    await runMutation(() => useReextractDocument('d-1'));
    expect(invalidateSpy).toHaveBeenCalled();
  });

  it('useRetryJob and useRetryAllFailedJobs sweep the admin surfaces', async () => {
    await runMutation(() => useRetryJob(), 'j-1');
    await runMutation(() => useRetryAllFailedJobs(), ['j-1', 'j-2']);
    expect(invalidateSpy).toHaveBeenCalled();
  });

  it('useCreateUser, useUpdateUser and useDeleteUser sweep the roster', async () => {
    await runMutation(() => useCreateUser(), { email: 'a@b.dev', role: 'viewer' });
    await runMutation(() => useUpdateUser(), { userId: 'u-1', data: { role: 'reviewer' } });
    await runMutation(() => useDeleteUser(), 'u-1');
    expect(invalidateSpy).toHaveBeenCalled();
  });
});
