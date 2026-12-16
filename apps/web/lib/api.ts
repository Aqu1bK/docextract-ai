// docextract-ai/apps/web/lib/api.ts

import { env } from './env';
import { createClient } from './supabase-browser';

/**
 * Typed client for the FastAPI backend (`/api/v1`).
 *
 * One fetch wrapper owns everything the backend's contract needs: the
 * Authorization header (from the Supabase session), JSON content type,
 * and the error envelope. Every call goes through it, so "attach the
 * token, unwrap the envelope" is written once instead of per screen.
 *
 * The session comes from the browser client's cookie jar: getSession()
 * reads (and, if needed, refreshes) the session the @supabase/ssr factory
 * keeps in cookies, so the token is fresh at call time. Requests without
 * a session are sent unauthenticated — the backend's 401 is the honest
 * answer, and pages treat it as data.
 */

/** The backend's error envelope: { error: { code, message, details } }. */
export interface ApiErrorEnvelope {
  error: { code: string; message: string; details: unknown };
}

/**
 * Error type carrying the backend's code + message.
 *
 * Thrown for any non-2xx response so callers can branch on `code`
 * (e.g. VALIDATION_ERROR vs STORAGE_VERIFICATION_FAILED) without
 * parsing strings.
 */
export class ApiError extends Error {
  /** Backend error code, e.g. UNAUTHORIZED or VALIDATION_ERROR. */
  readonly code: string;
  /** Machine-readable details from the envelope, when present. */
  readonly details: unknown;
  /** HTTP status of the failed response. */
  readonly status: number;

  constructor(code: string, message: string, status: number, details: unknown) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

/** One page of documents, as GET /documents returns (raw backend shape). */
export interface DocumentRecord {
  id: string;
  file_name: string;
  content_type: string;
  status: string;
  page_count: number | null;
  sha256: string;
  size_bytes: number;
  created_at: string;
}

/** GET /documents response body. */
export interface DocumentsListResponse {
  documents: DocumentRecord[];
  total: number;
}

/** POST /documents/upload-url response body. */
export interface UploadUrlResponse {
  document_id: string;
  upload_url: string;
  upload_method: string;
  upload_headers: Record<string, string>;
  storage_path: string;
  max_size_bytes: number;
  expires_in_seconds: number;
}

/** POST /documents (confirm) response body. */
export interface ConfirmUploadResponse {
  document: DocumentRecord;
  duplicate_of_document_id: string | null;
}

/**
 * Pipeline status values matching the backend's DocumentStatus enum.
 *
 * (9B) A closed union of the nine states a document moves through; the
 * register's badge map and the review-queue's WHERE clause both read
 * from this union, so a typo would fail at the type-check step rather
 * than ship as a silent string comparison.
 */
export type DocumentStatus =
  | 'uploaded'
  | 'queued'
  | 'processing'
  | 'needs_review'
  | 'ready_for_review'
  | 'approved'
  | 'rejected'
  | 'failed'
  | 'archived';

/**
 * One document summary — the client-side shape for list rows.
 *
 * (9B) camelCase fields (``filename``, not ``file_name``) because the
 * register renders these often and the front-end style guide prefers
 * camelCase at the rendering layer. The raw ``DocumentRecord`` shape
 * still travels the wire; ``toSummary`` in ``api.ts`` transforms it
 * before the query cache stores it.
 */
export type DocumentSummary = {
  id: string;
  filename: string;
  content_type: string;
  status: DocumentStatus;
  page_count: number | null;
  sha256: string;
  size_bytes: number;
  created_at: string;
};

/**
 * Paginated list wrapper (9B contract).
 *
 * Wraps a page of items with the metadata a pager needs: ``page``,
 * ``page_size``, ``total``, and the derived ``total_pages``. The
 * register's skip/limit state is translated to ``page`` here so the
 * table component can render "page 1 of N" directly.
 */
export type Paginated<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
};

/**
 * Transform backend's ``DocumentRecord`` → ``DocumentSummary``.
 *
 * The single place the snake_case-to-camelCase rename happens; every
 * caller that needs a summary for rendering goes through this, so the
 * rename can't drift across consumers.
 */
function toSummary(record: DocumentRecord): DocumentSummary {
  return {
    id: record.id,
    filename: record.file_name,
    content_type: record.content_type,
    status: record.status as DocumentStatus,
    page_count: record.page_count,
    sha256: record.sha256,
    size_bytes: record.size_bytes,
    created_at: record.created_at,
  };
}

/** One extracted field, as GET /review/documents/{id}/fields returns. */
export interface FieldRecord {
  id: string;
  field_key: string;
  field_label: string;
  value_text: string | null;
  confidence: number;
  source: string;
  page_number: number | null;
  review_status: string;
  original_value_text: string | null;
  is_required: boolean;
}

/**
 * The wire shape of one extracted field, exactly as FastAPI emits it.
 *
 * Pydantic v2 serializes ``decimal.Decimal`` as a JSON string in JSON
 * mode — its documented, precision-preserving default — so confidence
 * arrives as e.g. "0.42", and the OpenAPI schema declares it as
 * {"type": "string"} for the same reason. The client-facing
 * FieldRecord promises a number; toField below is the single place
 * those two truths meet, so no component ever calls a Number method
 * on a string.
 */
interface FieldRecordWire extends Omit<FieldRecord, 'confidence'> {
  confidence: string;
}

/** Reconcile wire shape with client shape: Decimal-string → number. */
function toField(wire: FieldRecordWire): FieldRecord {
  return { ...wire, confidence: Number(wire.confidence) };
}

/** One audit log row, as GET /audit/documents/{id}/logs returns. */
export interface AuditLogRecord {
  id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  actor_user_id: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

/** One export row, as GET /exports/documents/{id}/exports returns. */
export interface ExportRecord {
  id: string;
  format: 'json' | 'csv';
  status: 'pending' | 'completed' | 'failed';
  row_count: number | null;
  expires_at: string | null;
  created_at: string;
  completed_at: string | null;
  error_message: string | null;
}

/** GET /extraction/documents/{id}/extraction-status response body. */
export interface ExtractionStatusResponse {
  document_status: string;
  latest_job: {
    id: string;
    status: string;
    attempts: number;
    max_attempts: number;
    error_code: string | null;
    error_message: string | null;
    created_at: string;
    completed_at: string | null;
  } | null;
}

/**
 * One extraction job row as POST /extraction/documents/{id}/reextract
 * returns it (Phase 11.7) — the retry/reset/re-extract response body.
 *
 * The wire shape mirrors the API's ExtractionJobOut: the job the button
 * just reset (retry) or minted (re-extract), with the status and attempt
 * counter the Job tab renders on its next (invalidated) read.
 */
export interface ExtractionJobRecord {
  id: string;
  status: string;
  attempts: number;
  max_attempts: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

/** GET /documents/summary response body (Phase 9D). */
export interface DocumentsSummaryResponse {
  total: number;
  awaiting_review: number;
  in_pipeline: number;
  approved: number;
  failed: number;
  by_status: Record<string, number>;
}

/** GET /review/queue response body — the register's shape, queue-scoped. */
export type ReviewQueueResponse = DocumentsListResponse;

/** One org-wide export row: ExportRecord plus its document's name (9D). */
export interface ExportListItemRecord extends ExportRecord {
  document_id: string;
  document_file_name: string;
}

// ----------------------------------------------------------------------
// Phase 11.5 — the admin operations surface: failed-job triage and the
// usage stats the admin workspace renders. Only callers holding the
// matching capability reach these; the backend enforces it, the query
// layer just avoids firing requests the config did not ask for.
// ----------------------------------------------------------------------

/** One failed extraction job, as GET /admin/jobs/failed returns. */
export interface FailedJobRecord {
  id: string;
  document_id: string;
  status: string;
  attempts: number;
  max_attempts: number;
  error_code: string | null;
  error_message: string | null;
  failed_at: string | null;
  created_at: string;
  updated_at: string;
}

/** GET /admin/jobs/failed response body — the triage list plus both counts. */
export interface FailedJobsResponse {
  total: number;
  failed_last_24h: number;
  jobs: FailedJobRecord[];
}

/** GET /admin/stats/active-users response body. */
export interface ActiveUsersStatResponse {
  active_users: number;
  window_days: number;
}

/** GET /admin/stats/storage response body. */
export interface StorageUsedResponse {
  total_bytes: number;
  document_count: number;
}

// ----------------------------------------------------------------------
// Phase 12 — the administration surface: user management. Wire shapes
// match the Pydantic models in apps/api/app/schemas/users.py
// field-for-field. (12.6: the settings half of this block was removed
// with the Settings feature — ADR-008 — leaving users CRUD + activity.)
// ----------------------------------------------------------------------

/** The four role names the backend's RoleName enum can return. */
export type UserRole = 'admin' | 'reviewer' | 'uploader' | 'viewer';

/** One managed user, as GET /users returns. */
export interface UserRecord {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  roles: string[];
  created_at: string;
}

/** POST /users request body — the invite form. */
export interface UserCreateRequest {
  email: string;
  full_name: string;
  role: UserRole;
}

/** PATCH /users/{id} request body — role and/or status, both optional. */
export interface UserUpdateRequest {
  role?: UserRole;
  is_active?: boolean;
}

/**
 * Fetch a backend path with the session token, returning parsed JSON.
 *
 * `path` is the part after the /api/v1 base ("/documents", not the full
 * URL). Non-2xx responses are parsed as the error envelope and raised as
 * ApiError; network failures propagate as native TypeError (fetch's
 * behavior), which callers surface as a generic toast.
 */
async function fetchWithAuth<T>(path: string, init: RequestInit = {}): Promise<T> {
  const supabase = createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...(init.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    ...(session !== null ? { Authorization: `Bearer ${session.access_token}` } : {}),
    ...(init.headers as Record<string, string> | undefined),
  };

  const response = await fetch(`${env.apiBaseUrl}${path}`, { ...init, headers });

  if (!response.ok) {
    let code = 'HTTP_ERROR';
    let message = `Request failed with status ${response.status}`;
    let details: unknown = null;

    try {
      const envelope = (await response.json()) as ApiErrorEnvelope;
      code = envelope.error?.code ?? code;
      message = envelope.error?.message ?? message;
      details = envelope.error?.details ?? null;
    } catch {
      // Non-JSON body (proxy error, empty 500): keep the status-based defaults.
    }

    throw new ApiError(code, message, response.status, details);
  }

  // 204-style empty bodies (the users DELETE) parse as null.
  const text = await response.text();
  return (text === '' ? null : JSON.parse(text)) as T;
}

/**
 * The backend surface Phases 9B, 9C, 9D, 11.5, and 12 need: list,
 * detail, the two-step upload flow, review/audit/export reads and
 * mutations, the job status poll, the source-PDF read URL, the
 * workspace surfaces (summary, review queue, org-wide exports, org-wide
 * audit), the admin operations (failed jobs, retry, usage stats), and
 * the administration surface (users CRUD + activity). One place to
 * extend, not many.
 */
export const api = {
  /**
   * GET /documents — one page of the org's documents, newest first.
   *
   * (9B) Returns ``Paginated<DocumentSummary>``: the raw backend
   * response is mapped through ``toSummary`` and wrapped with paging
   * metadata so the table can render page numbers without a second
   * round-trip.
   *
   * (11.5) The register is server-side scoped per role (all / own /
   * approved); the client sends no scope and does no filtering.
   */
  getDocuments(
    params: { page?: number; pageSize?: number } = {},
  ): Promise<Paginated<DocumentSummary>> {
    const page = params.page ?? 1;
    const pageSize = params.pageSize ?? 20;
    const skip = (page - 1) * pageSize;
    const query = new URLSearchParams({
      skip: String(skip),
      limit: String(pageSize),
    });
    return fetchWithAuth<DocumentsListResponse>(`/documents?${query.toString()}`).then((res) => ({
      items: res.documents.map(toSummary),
      total: res.total,
      page,
      page_size: pageSize,
      total_pages: Math.max(1, Math.ceil(res.total / pageSize)),
    }));
  },

  /** GET /documents/{id} — one document's metadata. */
  getDocument(id: string): Promise<DocumentRecord> {
    return fetchWithAuth<DocumentRecord>(`/documents/${id}`);
  },

  /** GET /review/documents/{id}/fields — every field with review status. */
  getDocumentFields(documentId: string): Promise<FieldRecord[]> {
    return fetchWithAuth<FieldRecordWire[]>(`/review/documents/${documentId}/fields`).then(
      (rows) => rows.map(toField),
    );
  },

  /** PATCH /review/fields/{id} — correct one field's value. */
  correctField(fieldId: string, data: { value: string; reason?: string }): Promise<FieldRecord> {
    return fetchWithAuth<FieldRecord>(`/review/fields/${fieldId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
  },

  /** POST /review/fields/{id}/accept — endorse the machine value. */
  acceptField(fieldId: string): Promise<FieldRecord> {
    return fetchWithAuth<FieldRecord>(`/review/fields/${fieldId}/accept`, { method: 'POST' });
  },

  /** POST /review/fields/{id}/reject — clear the field, keep the original. */
  rejectField(fieldId: string, data: { reason?: string }): Promise<FieldRecord> {
    return fetchWithAuth<FieldRecord>(`/review/fields/${fieldId}/reject`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  /** POST /review/fields/{id}/revert — restore the machine value, reopen as pending. */
  revertField(fieldId: string): Promise<FieldRecord> {
    return fetchWithAuth<FieldRecord>(`/review/fields/${fieldId}/revert`, { method: 'POST' });
  },

  /** POST /review/documents/{id}/approve — the document-level verdict. */
  approveDocument(documentId: string): Promise<DocumentRecord> {
    return fetchWithAuth<DocumentRecord>(`/review/documents/${documentId}/approve`, {
      method: 'POST',
    });
  },

  /** POST /review/documents/{id}/reject — reject the document. */
  rejectDocument(documentId: string, data: { reason?: string }): Promise<DocumentRecord> {
    return fetchWithAuth<DocumentRecord>(`/review/documents/${documentId}/reject`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  /** GET /audit/documents/{id}/logs — the append-only trail, newest first. */
  getAuditLogs(documentId: string): Promise<AuditLogRecord[]> {
    return fetchWithAuth<AuditLogRecord[]>(`/audit/documents/${documentId}/logs`);
  },

  /** GET /exports/documents/{id}/exports — past exports, newest first. */
  getExports(documentId: string): Promise<ExportRecord[]> {
    return fetchWithAuth<ExportRecord[]>(`/exports/documents/${documentId}/exports`);
  },

  /** POST /exports/documents/{id}/export — generate one export (json/csv). */
  createExport(documentId: string, data: { format: 'json' | 'csv' }): Promise<ExportRecord> {
    return fetchWithAuth<ExportRecord>(`/exports/documents/${documentId}/export`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  /** GET /extraction/documents/{id}/extraction-status — document + latest job. */
  getExtractionStatus(documentId: string): Promise<ExtractionStatusResponse> {
    return fetchWithAuth<ExtractionStatusResponse>(
      `/extraction/documents/${documentId}/extraction-status`,
    );
  },

  /**
   * POST /extraction/documents/{id}/reextract — retry the failed job in
   * place, or mint a fresh run for a settled one (Phase 11.7).
   *
   * Backend errors branch on `code`: JOB_ACTIVE 409 while a run is in
   * flight, VERDICT_CLOSED 409 on an approved/rejected document.
   */
  reextractDocument(documentId: string): Promise<ExtractionJobRecord> {
    return fetchWithAuth<ExtractionJobRecord>(
      `/extraction/documents/${documentId}/reextract`,
      { method: 'POST' },
    );
  },

  // ---------------------------------------------------------------------
  // Phase 9D — the workspace surfaces: summary, review queue, org-wide
  // export register, org-wide audit trail. Read-only, one call each.
  // ---------------------------------------------------------------------

  /** GET /documents/summary — the caller's document counts by status bucket. */
  getDocumentsSummary(): Promise<DocumentsSummaryResponse> {
    return fetchWithAuth<DocumentsSummaryResponse>('/documents/summary');
  },

  /** GET /review/queue — the org's reviewable documents, newest first. */
  getReviewQueue(params: { skip?: number; limit?: number } = {}): Promise<ReviewQueueResponse> {
    const query = new URLSearchParams({
      skip: String(params.skip ?? 0),
      limit: String(params.limit ?? 20),
    });
    return fetchWithAuth<ReviewQueueResponse>(`/review/queue?${query.toString()}`);
  },

  /** GET /exports — the org's exports across documents, newest first. */
  getOrgExports(params: { skip?: number; limit?: number } = {}): Promise<ExportListItemRecord[]> {
    const query = new URLSearchParams({
      skip: String(params.skip ?? 0),
      limit: String(params.limit ?? 20),
    });
    return fetchWithAuth<ExportListItemRecord[]>(`/exports?${query.toString()}`);
  },

  /** GET /audit/logs — the org's audit trail across entities, newest first. */
  getOrgAuditLogs(params: { skip?: number; limit?: number } = {}): Promise<AuditLogRecord[]> {
    const query = new URLSearchParams({
      skip: String(params.skip ?? 0),
      limit: String(params.limit ?? 20),
    });
    return fetchWithAuth<AuditLogRecord[]>(`/audit/logs?${query.toString()}`);
  },

  // ---------------------------------------------------------------------
  // Phase 11.5 — the admin operations surface. Failed-job triage and
  // usage stats, read (and one mutation) through the same wrapper; the
  // queries layer enables these only for the admin workspace so no other
  // role ever fires (and 403s on) a call it cannot use.
  // ---------------------------------------------------------------------

  /** GET /admin/jobs/failed — the failed-job triage list plus both counts. */
  getFailedJobs(params: { limit?: number } = {}): Promise<FailedJobsResponse> {
    const query = new URLSearchParams({ limit: String(params.limit ?? 20) });
    return fetchWithAuth<FailedJobsResponse>(`/admin/jobs/failed?${query.toString()}`);
  },

  /** POST /admin/jobs/{id}/retry — reset one failed job to pending. */
  retryJob(jobId: string): Promise<{ job: FailedJobRecord }> {
    return fetchWithAuth<{ job: FailedJobRecord }>(`/admin/jobs/${jobId}/retry`, {
      method: 'POST',
    });
  },

  /** GET /admin/stats/active-users — unique users active in the last 7 days. */
  getActiveUsersStat(): Promise<ActiveUsersStatResponse> {
    return fetchWithAuth<ActiveUsersStatResponse>('/admin/stats/active-users');
  },

  /** GET /admin/stats/storage — total storage the org's documents occupy. */
  getStorageUsedStat(): Promise<StorageUsedResponse> {
    return fetchWithAuth<StorageUsedResponse>('/admin/stats/storage');
  },

  // ---------------------------------------------------------------------
  // Phase 12 — the administration surface. Users (list/invite/edit/
  // deactivate/activity) rides the same wrapper; every route is
  // admin-gated server-side, and this page only renders for callers
  // whose guard already passed that gate. (12.6: the settings methods
  // were removed with the feature.)
  // ---------------------------------------------------------------------

  /** GET /users — the org's users with their roles, server-side filtered. */
  getUsers(
    params: { search?: string; role?: UserRole; status?: 'active' | 'inactive' } = {},
  ): Promise<UserRecord[]> {
    // Only sent filters become query params — the same contract the
    // register's pagination uses, so an unset filter is no filter.
    const entries = Object.entries(params).filter(([, value]) => value !== undefined && value !== '');
    const suffix =
      entries.length === 0
        ? ''
        : `?${new URLSearchParams(entries.map(([key, value]) => [key, String(value)])).toString()}`;
    return fetchWithAuth<UserRecord[]>(`/users${suffix}`);
  },

  /** POST /users — the invite form: workspace record + first role. */
  createUser(data: UserCreateRequest): Promise<UserRecord> {
    return fetchWithAuth<UserRecord>('/users', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  /** PATCH /users/{id} — change role and/or activation status. */
  updateUser(userId: string, data: UserUpdateRequest): Promise<UserRecord> {
    return fetchWithAuth<UserRecord>(`/users/${userId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
  },

  /**
   * DELETE /users/{id} — soft delete: deactivation, audit history kept.
   *
   * 204 with an empty body; the wrapper's '' → null path covers it.
   */
  deleteUser(userId: string): Promise<void> {
    return fetchWithAuth<void>(`/users/${userId}`, { method: 'DELETE' });
  },

  /** GET /users/{id}/activity — that user's recorded actions, newest first. */
  getUserActivity(userId: string): Promise<AuditLogRecord[]> {
    return fetchWithAuth<AuditLogRecord[]>(`/users/${userId}/activity`);
  },

  /** POST /documents/upload-url — step 1 of the upload flow: mint the signed URL. */
  requestUploadUrl(data: {
    file_name: string;
    content_type: string;
    size_bytes: number;
  }): Promise<UploadUrlResponse> {
    return fetchWithAuth<UploadUrlResponse>('/documents/upload-url', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  /** POST /documents — step 2: confirm the object landed in storage. */
  confirmUpload(data: {
    document_id: string;
    storage_path: string;
    file_name: string;
    content_type: string;
    size_bytes: number;
  }): Promise<ConfirmUploadResponse> {
    return fetchWithAuth<ConfirmUploadResponse>('/documents', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  /**
   * GET /documents/{id}/download — the source PDF's bytes as a blob URL.
   *
   * The endpoint responds with the object's bytes; calling it with
   * fetch and reading the blob URL gives the viewer a same-origin URL
   * pdf.js can load, while the Authorization header (which a plain
   * <a href> cannot carry) authenticates the read.
   */
  getDocumentDownloadUrl(id: string): Promise<string> {
    return fetchBytesAsBlobUrl(`/documents/${id}/download`, 'application/pdf');
  },

  /**
   * GET /documents/{id}/exports/{id}/download — an export file's bytes
   * as a blob URL.
   *
   * The same constraint as the source PDF: the endpoint authorizes with
   * the Bearer header, which a plain <a href> cannot attach, so the row
   * fetches the bytes with the session and object-URLs them — the
   * download attribute then saves them under the export's own name.
   */
  getExportDownloadUrl(documentId: string, exportId: string): Promise<string> {
    // The export router is mounted at /exports, so the download route's
    // full path carries that prefix — unlike the source-PDF download,
    // which lives on the documents router.
    return fetchBytesAsBlobUrl(
      `/exports/documents/${documentId}/exports/${exportId}/download`,
      'application/octet-stream',
    );
  },
};

/**
 * One authenticated byte fetch → one blob URL, for every download this
 * app offers (source PDF, export files): the Authorization header rides
 * on a fetch (impossible for a plain link), and the object URL is then
 * same-origin, cacheable, and — with `download` — a save dialog.
 */
async function fetchBytesAsBlobUrl(path: string, accept: string): Promise<string> {
  const supabase = createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  const headers: Record<string, string> = {
    Accept: accept,
    ...(session !== null ? { Authorization: `Bearer ${session.access_token}` } : {}),
  };

  const response = await fetch(`${env.apiBaseUrl}${path}`, { headers });
  if (!response.ok) {
    throw new ApiError('DOWNLOAD_FAILED', 'The file could not be fetched.', response.status, null);
  }

  const blob = await response.blob();
  return URL.createObjectURL(blob);
}