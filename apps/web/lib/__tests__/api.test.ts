// docextract-ai/apps/web/lib/__tests__/api.test.ts

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, api } from '../api';

/**
 * api.test.ts — the backend client's contract, proven at the boundary.
 *
 * Every api.* method is one function that owns a path, an HTTP verb, and
 * (for mutations) a JSON body — the tests pin those contracts against a
 * stubbed fetch, plus the shared behaviors: the Authorization header
 * from the Supabase session, envelope → ApiError mapping (code,
 * message, details preserved; non-JSON bodies fall back to HTTP_ERROR),
 * empty-body → null, and the wire→domain transforms (toSummary, toField,
 * wire confidence string → number).
 *
 * This file exists because the coverage ratchet found 35 of api.ts's 36
 * functions untested (the 2026-12-30 functions-metric regression): the
 * client's boundary logic was only ever exercised through component
 * tests that mock this module.
 */

const { fetchMock } = vi.hoisted(() => ({ fetchMock: vi.fn() }));

vi.mock('../supabase-browser', () => ({
  createClient: () => ({
    auth: {
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: 'test-access-token' } },
      }),
    },
  }),
}));

vi.stubGlobal('fetch', fetchMock);
URL.createObjectURL = vi.fn().mockReturnValue('blob:mock-url') as unknown as typeof URL.createObjectURL;
URL.revokeObjectURL = vi.fn() as unknown as typeof URL.revokeObjectURL;

function jsonOnce(body: unknown, init: { ok?: boolean; status?: number } = {}) {
  fetchMock.mockResolvedValueOnce({
    ok: init.ok ?? true,
    status: init.status ?? 200,
    text: () => Promise.resolve(JSON.stringify(body)),
    json: () => Promise.resolve(body),
  });
}

function emptyOnce(status = 204) {
  fetchMock.mockResolvedValueOnce({
    ok: true,
    status,
    text: () => Promise.resolve(''),
    json: () => Promise.reject(new Error('no body')),
  });
}

const DOCUMENT_WIRE = {
  id: 'd-1',
  file_name: 'invoice.pdf',
  content_type: 'application/pdf',
  status: 'READY_FOR_REVIEW',
  page_count: 1,
  sha256: 'abc',
  size_bytes: 2048,
  created_at: '2026-12-30T00:00:00Z',
};

beforeEach(() => {
  fetchMock.mockReset();
});

describe('api — auth header and error envelope', () => {
  it('attaches the Supabase session token as the Authorization header', async () => {
    jsonOnce({ documents: [], total: 0 });
    await api.getDocuments();
    const [, init] = fetchMock.mock.calls[0];
    expect((init.headers as Record<string, string>).Authorization).toBe(
      'Bearer test-access-token',
    );
  });

  it('maps an error envelope to ApiError with code, message and details preserved', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 409,
      text: () =>
        Promise.resolve(
          JSON.stringify({
            error: {
              code: 'APPROVAL_BLOCKED',
              message: 'Document cannot be approved.',
              details: { blockers: ['required_field_missing'], missing_required_roles: ['total'] },
            },
          }),
        ),
      json: () =>
        Promise.resolve({
          error: {
            code: 'APPROVAL_BLOCKED',
            message: 'Document cannot be approved.',
            details: { blockers: ['required_field_missing'], missing_required_roles: ['total'] },
          },
        }),
    });
    await expect(api.approveDocument('d-1')).rejects.toMatchObject({
      code: 'APPROVAL_BLOCKED',
      message: 'Document cannot be approved.',
      status: 409,
      details: { blockers: ['required_field_missing'], missing_required_roles: ['total'] },
    });
  });

  it('falls back to HTTP_ERROR when an error body is not JSON', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 502,
      text: () => Promise.resolve('<html>gateway error</html>'),
      json: () => Promise.reject(new Error('not json')),
    });
    await expect(api.getDocument('d-1')).rejects.toMatchObject({
      code: 'HTTP_ERROR',
      message: 'Request failed with status 502',
    });
  });

  it('returns null for empty-body responses (the users DELETE case)', async () => {
    emptyOnce();
    await expect(api.deleteUser('u-1')).resolves.toBeNull();
  });
});

describe('api — document and review contracts', () => {
  it('getDocuments maps the wire page through toSummary with paging math', async () => {
    jsonOnce({
      documents: [
        {
          id: 'd-1',
          file_name: 'invoice.pdf',
          status: 'READY_FOR_REVIEW',
          size_bytes: 2048,
          created_at: '2026-12-30T00:00:00Z',
        },
      ],
      total: 41,
    });
    const page = await api.getDocuments({ page: 3, pageSize: 20 });
    const [url] = fetchMock.mock.calls[0];
    expect(url).toContain('/documents?skip=40&limit=20');
    expect(page.total_pages).toBe(3);
    expect(page.items[0]).toMatchObject({ id: 'd-1', status: 'READY_FOR_REVIEW' });
  });

  it('getDocumentFields converts the wire confidence string to a number', async () => {
    jsonOnce([
      {
        id: 'f-1',
        field_key: 'grand_total',
        field_label: 'Grand Total',
        value_text: '870.00',
        confidence: '0.9800',
        source: 'vision_llm',
        page_number: 1,
        review_status: 'ACCEPTED',
        original_value_text: null,
        is_required: true,
      },
    ]);
    const fields = await api.getDocumentFields('d-1');
    expect(fields[0].confidence).toBe(0.98);
    expect(fields[0].review_status).toBe('ACCEPTED');
  });

  it.each([
    ['correctField', (api_: typeof api) => api_.correctField('f-1', { value: '12.00', reason: 'typo' }), '/review/fields/f-1', 'PATCH'],
    ['acceptField', (api_: typeof api) => api_.acceptField('f-1'), '/review/fields/f-1/accept', 'POST'],
    ['rejectField', (api_: typeof api) => api_.rejectField('f-1', { reason: 'wrong' }), '/review/fields/f-1/reject', 'POST'],
    ['revertField', (api_: typeof api) => api_.revertField('f-1'), '/review/fields/f-1/revert', 'POST'],
  ])('%s sends the documented method and path', async (_name, call, path, method) => {
    jsonOnce(DOCUMENT_WIRE);
    await call(api);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain(path);
    expect(init.method).toBe(method);
  });

  it('approveDocument POSTs and returns the approved document', async () => {
    jsonOnce(DOCUMENT_WIRE);
    const doc = await api.approveDocument('d-1');
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain('/review/documents/d-1/approve');
    expect(init.method).toBe('POST');
    expect(doc.id).toBe('d-1');
  });

  it('rejectDocument POSTs the optional reason', async () => {
    jsonOnce(DOCUMENT_WIRE);
    await api.rejectDocument('d-1', { reason: 'unusable' });
    const [, init] = fetchMock.mock.calls[0];
    expect(init.body).toBe(JSON.stringify({ reason: 'unusable' }));
  });
});

describe('api — workspace, admin and download contracts', () => {
  it.each([
    ['getAuditLogs', (api_: typeof api) => api_.getAuditLogs('d-1'), '/audit/documents/d-1/logs'],
    ['getExports', (api_: typeof api) => api_.getExports('d-1'), '/exports/documents/d-1/exports'],
    ['createExport', (api_: typeof api) => api_.createExport('d-1', { format: 'json' }), '/exports/documents/d-1/export'],
    ['getExtractionStatus', (api_: typeof api) => api_.getExtractionStatus('d-1'), '/extraction/documents/d-1/extraction-status'],
    ['reextractDocument', (api_: typeof api) => api_.reextractDocument('d-1'), '/extraction/documents/d-1/reextract'],
    ['getDocumentsSummary', (api_: typeof api) => api_.getDocumentsSummary(), '/documents/summary'],
    ['getReviewQueue', (api_: typeof api) => api_.getReviewQueue(), '/review/queue'],
    ['getOrgExports', (api_: typeof api) => api_.getOrgExports(), '/exports'],
    ['getOrgAuditLogs', (api_: typeof api) => api_.getOrgAuditLogs(), '/audit/logs'],
    ['getFailedJobs', (api_: typeof api) => api_.getFailedJobs(), '/admin/jobs/failed'],
    ['retryJob', (api_: typeof api) => api_.retryJob('j-1'), '/admin/jobs/j-1/retry'],
    ['getActiveUsersStat', (api_: typeof api) => api_.getActiveUsersStat(), '/admin/stats/active-users'],
    ['getStorageUsedStat', (api_: typeof api) => api_.getStorageUsedStat(), '/admin/stats/storage'],
    ['getUserActivity', (api_: typeof api) => api_.getUserActivity('u-1'), '/users/u-1/activity'],
  ])('%s hits the documented path', async (_name, call, path) => {
    jsonOnce({});
    await call(api);
    const [url] = fetchMock.mock.calls[0];
    expect(url).toContain(path);
  });

  it('users CRUD covers list, create, update and delete', async () => {
    jsonOnce([]);
    await api.getUsers({ search: 'ra', role: 'reviewer', status: 'active' });
    const [listUrl] = fetchMock.mock.calls[0];
    expect(listUrl).toContain('/users?');

    jsonOnce({});
    await api.createUser({ email: 'a@b.dev', role: 'viewer' } as never);
    jsonOnce({});
    await api.updateUser('u-1', { role: 'reviewer' });
    emptyOnce();
    await api.deleteUser('u-1');
    const [, createInit] = fetchMock.mock.calls[1];
    const [, updateInit] = fetchMock.mock.calls[2];
    expect(createInit.method).toBe('POST');
    expect(updateInit.method).toBe('PATCH');
  });

  it('requestUploadUrl and confirmUpload drive the two-step contract', async () => {
    jsonOnce({
      document_id: 'd-9',
      upload_url: 'https://storage.test/signed',
      upload_method: 'PUT',
      upload_headers: {},
      storage_path: 'org/d-9.pdf',
      max_size_bytes: 10_485_760,
      expires_in_seconds: 3600,
    });
    const upload = await api.requestUploadUrl({
      file_name: 'bill.pdf',
      content_type: 'application/pdf',
      size_bytes: 2048,
    });
    expect(upload.document_id).toBe('d-9');

    jsonOnce({
      document: { ...DOCUMENT_WIRE, id: 'd-9' },
      duplicate_of_document_id: null,
    });
    const confirmed = await api.confirmUpload({
      document_id: 'd-9',
      storage_path: 'org/d-9.pdf',
      file_name: 'bill.pdf',
      content_type: 'application/pdf',
      size_bytes: 2048,
    });
    expect(confirmed.document.id).toBe('d-9');
  });

  it('download endpoints return blob object URLs', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      blob: () => Promise.resolve(new Blob(['bytes'])),
    });
    await expect(api.getDocumentDownloadUrl('d-1')).resolves.toBe('blob:mock-url');

    fetchMock.mockResolvedValueOnce({
      ok: true,
      blob: () => Promise.resolve(new Blob(['bytes'])),
    });
    await expect(api.getExportDownloadUrl('d-1', 'e-1')).resolves.toBe('blob:mock-url');
  });
});
