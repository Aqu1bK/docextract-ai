// docextract-ai/apps/web/lib/queries.ts

import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import type {
  ApiError,
  AuditLogRecord,
  DocumentSummary,
  Paginated,
  UserCreateRequest,
  UserRecord,
  UserUpdateRequest,
} from './api';
import { api } from './api';

/**
 * TanStack Query hooks — the app's only data-layer entry points.
 *
 * Queries (`useDocuments`) read server state: one queryKey per parameter
 * set, so page 2 and page 3 are separately cached and "back" is instant.
 * Mutations (`useUploadDocument`) write server state and then invalidate
 * the affected queryKey, which refetches the documents list in the
 * background — the list never shows an upload the backend has not
 * confirmed. TanStack v5 signature: object arguments only
 * (useQuery({ queryKey, queryFn }), useMutation({ mutationFn, ... })).
 *
 * Phase 9C adds the review surface's hooks: document detail, fields,
 * audit logs, exports, the polling extraction status (refetchInterval
 * that stops on terminal states), the field/document mutations, the
 * export creation, and the source-PDF blob URL. Field and document
 * mutations invalidate both their own key and the document's, so the
 * status badge and the approval panel's blockers update in the same
 * sweep as the row the reviewer acted on.
 *
 * Phase 9D adds the workspace surfaces (summary, review queue,
 * org-wide exports, org-wide audit) and extends the invalidation
 * sweeps of every verdict mutation so every screen showing the same
 * fact refreshes together.
 *
 * Phase 11.5 adds the admin operations hooks (failed jobs, retry,
 * usage stats) and role-gates fetching with TanStack v5's `enabled`
 * option: hooks are always called (React's rules of hooks) but only the
 * workspace's config decides which ones actually fire, so a reviewer's
 * dashboard never sends a request the backend would 403. The retry
 * mutations sweep the same keys the verdict mutations do — a requeued
 * job moves a document back into the pipeline, and every surface
 * showing that fact must refresh with it.
 *
 * Phase 12 adds the administration hooks: the users roster (server-side
 * filtered — one queryKey per filter set), the invite/edit/deactivate
 * mutations (which also sweep the org audit trail, because every one of
 * them writes a trail row), and the per-user activity read (enabled-
 * gated: it only fires while the activity modal holds the user). The
 * settings hooks were removed in 12.6 with the Settings feature itself
 * (ADR-008) — and with them the app's only optimistic mutation, whose
 * subject no longer exists.
 *
 * Phase 11.7 adds the UI-polish mutations: field revert (the undo half
 * of reject — same sweep as the other field mutations) and the per-
 * document re-extract (retry of a failed job, or a fresh run after a
 * succeeded one), which sweeps the status poll, the document, its
 * fields, the register, and the summary, because a document that
 * re-enters the pipeline moves on every surface that shows its status.
 */

/**
 * Documents list query, keyed by page so each page caches separately.
 *
 * (9B) Object params `{ page, pageSize }` keep the register's state
 * in one shape, ``keepPreviousData`` dims the stale page while the
 * next one loads instead of flashing the skeleton, and the
 * ``ApiError`` generic lets the error panel branch on
 * ``error.code`` (e.g. UNAUTHORIZED → redirect to /login).
 *
 * (11.5) The register is scoped server-side per role (all / own /
 * approved); the same key serves one signed-in role's data, and the
 * cache dies with the session.
 */
export function useDocuments(params: { page?: number; pageSize?: number } = {}) {
  const page = params.page ?? 1;
  const pageSize = params.pageSize ?? 20;
  return useQuery<Paginated<DocumentSummary>, ApiError>({
    queryKey: ['documents', page, pageSize],
    queryFn: () => api.getDocuments({ page, pageSize }),
    placeholderData: keepPreviousData,
  });
}

/**
 * The full two-step upload flow as one mutation.
 *
 * Step 1 mints the signed URL (API), step 2 PUTs the bytes to object
 * storage (never through the API), step 3 confirms (API). The three steps
 * are one mutation because they are one business action — a document —
 * and the caller (the upload page) should be able to treat "upload a
 * File" as a single async unit with one success and one failure path.
 *
 * (9B) The caller passes ``{ file }`` (one object, destructured) so the
 * upload page's state is a shape, not a naked File. The mutation returns
 * a ``DocumentSummary`` shape — ``id``, ``filename``, ``size_bytes``,
 * ``created_at`` — so the success toast can render the uploaded file's
 * facts without reaching back into the response envelope.
 *
 * `onSuccess` invalidates the documents key: every cached page of the
 * list is marked stale, active lists refetch, and the table shows the
 * new row without a manual refresh. Phase 9D also sweeps the dashboard
 * summary and review queue so the new document's status lands on every
 * workspace surface in the same tick.
 */
export function useUploadDocument() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ file }: { file: File }) => {
      // Step 1: request the signed upload URL from the API.
      const upload = await api.requestUploadUrl({
        file_name: file.name,
        content_type: file.type,
        size_bytes: file.size,
      });

      // Step 2: upload the bytes straight to storage with the signed URL.
      // The Content-Type header travels with the PUT so the stored object
      // matches what the API's confirm step will re-verify.
      const put = await fetch(upload.upload_url, {
        method: upload.upload_method,
        headers: { ...upload.upload_headers, 'Content-Type': file.type },
        body: file,
      });
      if (!put.ok) {
        throw new Error(`Storage upload failed with status ${put.status}`);
      }

      // Step 3: confirm with the API, which verifies the object and
      // writes the documents row.
      const confirmed = await api.confirmUpload({
        document_id: upload.document_id,
        storage_path: upload.storage_path,
        file_name: file.name,
        content_type: file.type,
        size_bytes: file.size,
      });

      // Return the DocumentSummary shape for the success toast.
      return {
        id: confirmed.document.id,
        filename: confirmed.document.file_name,
        size_bytes: confirmed.document.size_bytes,
        created_at: confirmed.document.created_at,
      };
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['documents'] });
      void queryClient.invalidateQueries({ queryKey: ['documents-summary'] });
      void queryClient.invalidateQueries({ queryKey: ['review-queue'] });
    },
  });
}

// ----------------------------------------------------------------------
// Phase 9C — the review surface's queries and mutations.
// ----------------------------------------------------------------------

/** One document's metadata, keyed by id. */
export function useDocumentDetail(documentId: string) {
  return useQuery({
    queryKey: ['document', documentId],
    queryFn: () => api.getDocument(documentId),
  });
}

/** Every extracted field of one document, keyed by document. */
export function useDocumentFields(documentId: string) {
  return useQuery({
    queryKey: ['document-fields', documentId],
    queryFn: () => api.getDocumentFields(documentId),
  });
}

/** One document's audit trail, newest first. */
export function useAuditLogs(documentId: string) {
  return useQuery({
    queryKey: ['audit-logs', documentId],
    queryFn: () => api.getAuditLogs(documentId),
  });
}

/** One document's past exports, newest first. */
export function useExports(documentId: string) {
  return useQuery({
    queryKey: ['exports', documentId],
    queryFn: () => api.getExports(documentId),
  });
}

/**
 * The extraction status poll: document status + latest job.
 *
 * refetchInterval as a callback is TanStack v5's terminal-state pattern:
 * the query inspects its own latest data and returns false to stop
 * polling once the document reaches a status the pipeline never leaves.
 * While mid-pipeline it returns 3000 — a page left open refreshes every
 * three seconds without a websocket and stops the moment there is
 * nothing left to wait for.
 */
export function useExtractionStatus(documentId: string) {
  return useQuery({
    queryKey: ['extraction-status', documentId],
    queryFn: () => api.getExtractionStatus(documentId),
    refetchInterval: (query) => {
      const status = query.state.data?.document_status;
      return ['approved', 'rejected', 'failed', 'archived'].includes(status ?? '') ? false : 3000;
    },
  });
}

/**
 * The source PDF as a blob URL for the review screen's PDF pane.
 *
 * The API download requires the Authorization header (a plain link
 * cannot carry it), so the query fetches the bytes with the session
 * token and object-URLs them — same-origin, which is exactly what
 * pdf.js's worker requires. The URL is revoked when the query's owner
 * unmounts (garbage collection handles the blob's backing data once
 * unreferenced; object URLs created per query instance are bounded by
 * the document detail screen's lifetime).
 */
export function useDocumentDownloadUrl(documentId: string) {
  return useQuery({
    queryKey: ['document-download', documentId],
    queryFn: () => api.getDocumentDownloadUrl(documentId),
    // A fetched blob never changes for one document id: never refetch.
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: Number.POSITIVE_INFINITY,
  });
}

/**
 * Correct one field: the reviewer's replacement value (and optional
 * reason) travel to PATCH; the machine original is preserved server-side.
 */
export function useCorrectField(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ fieldId, value, reason }: { fieldId: string; value: string; reason?: string }) =>
      api.correctField(fieldId, { value, reason }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['document-fields', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['document', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/** Accept one field's machine value unchanged. */
export function useAcceptField(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ fieldId }: { fieldId: string }) => api.acceptField(fieldId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['document-fields', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['document', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/** Reject one field: clear its value, keep the machine original. */
export function useRejectField(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ fieldId, reason }: { fieldId: string; reason?: string }) =>
      api.rejectField(fieldId, { reason }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['document-fields', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['document', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/**
 * Revert a rejected field: restore the machine value, return to pending.
 *
 * Same sweep as the other field mutations — the row, the document, the
 * trails — because a reopen changes exactly the facts those queries hold.
 */
export function useRevertField(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ fieldId }: { fieldId: string }) => api.revertField(fieldId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['document-fields', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['document', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/**
 * Approve the document (the backend enforces the blocking conditions).
 *
 * `retry: false` is stated explicitly even though it is TanStack's
 * mutation default: a 409 APPROVAL_BLOCKED is a refusal against current
 * resource state (RFC 9110 §15.5.10) — retrying unchanged cannot
 * succeed, and the panel renders the refusal's blockers instead.
 */
export function useApproveDocument(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.approveDocument(documentId),
    retry: false,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['document', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['documents-summary'] });
      void queryClient.invalidateQueries({ queryKey: ['review-queue'] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/** Reject the document with an optional reason for the trail. */
export function useRejectDocument(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ reason }: { reason?: string }) => api.rejectDocument(documentId, { reason }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['document', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['documents-summary'] });
      void queryClient.invalidateQueries({ queryKey: ['review-queue'] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/** Generate one export (JSON or CSV) and invalidate the document's list. */
export function useCreateExport(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ format }: { format: 'json' | 'csv' }) =>
      api.createExport(documentId, { format }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['exports', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['org-exports'] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/**
 * Retry or re-extract one document (the Job tab's per-document button).
 *
 * The sweep mirrors what the mutation changes: the status poll itself
 * (the Job tab re-reads the reset/minted job — the response carries the
 * new job, but the query cache holds the old one), the document and its
 * fields (a document that re-enters the pipeline has no reviewable
 * fields until the run completes; a re-extract replaces the field set
 * the cache still holds), the register and summary (the document's
 * status bucket moves back to in-pipeline), and the trails (the audit
 * row the backend wrote beside the job).
 */
export function useReextractDocument(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.reextractDocument(documentId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['extraction-status', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['document', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['document-fields', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      void queryClient.invalidateQueries({ queryKey: ['documents-summary'] });
      void queryClient.invalidateQueries({ queryKey: ['audit-logs', documentId] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/**
 * One completed export's file as a blob URL, for the row's save action.
 *
 * The same bearer-header constraint as the source PDF: the download
 * endpoint authorizes with the session token, which a plain link cannot
 * carry, so the bytes are fetched and object-URLed here. One query
 * instance per row (keyed by export id), each fetching at most once —
 * a completed export's bytes never change, so the URL stays good for
 * as long as the tab holds it.
 */
export function useExportDownloadUrl(documentId: string, exportId: string) {
  return useQuery({
    queryKey: ['export-download', documentId, exportId],
    queryFn: () => api.getExportDownloadUrl(documentId, exportId),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: Number.POSITIVE_INFINITY,
  });
}

// ----------------------------------------------------------------------
// Phase 9D — the workspace surfaces: summary, review queue, org-wide
// export register, org-wide audit trail. The mutations above sweep
// ['documents-summary'] and ['review-queue'] (and the org trails) in
// their onSuccess, so every verdict a reviewer renders on one screen
// updates every other screen that shows the same fact.
// ----------------------------------------------------------------------

/** The caller's document counts — one summary object, no page key. */
export function useDocumentsSummary() {
  return useQuery({
    queryKey: ['documents-summary'],
    queryFn: () => api.getDocumentsSummary(),
  });
}

/**
 * The org's reviewable documents, keyed by page like the register.
 *
 * (11.5) The endpoint now requires `documents:view_queue` (reviewer +
 * admin), so `enabled` defaults to true for those callers and the
 * dashboard passes false for workspaces that never show the queue —
 * TanStack v5's `enabled: false` keeps the hook mounted (rules of
 * hooks) without ever firing a request the backend would 403.
 */
export function useReviewQueue(skip = 0, limit = 20, enabled = true) {
  return useQuery({
    queryKey: ['review-queue', skip, limit],
    queryFn: () => api.getReviewQueue({ skip, limit }),
    enabled,
  });
}

/** The org's exports across documents, keyed by page. */
export function useOrgExports(skip = 0, limit = 20) {
  return useQuery({
    queryKey: ['org-exports', skip, limit],
    queryFn: () => api.getOrgExports({ skip, limit }),
  });
}

/** The org's audit trail across entities, keyed by page. */
export function useOrgAuditLogs(skip = 0, limit = 20) {
  return useQuery({
    queryKey: ['org-audit-logs', skip, limit],
    queryFn: () => api.getOrgAuditLogs({ skip, limit }),
  });
}

// ----------------------------------------------------------------------
// Phase 11.5 — the admin operations surface: failed-job triage and the
// usage stats. Every hook takes TanStack v5's `enabled` flag because the
// dashboard mounts one component for all four roles: the admin workspace
// enables them, the others never fire them (and never see a 403).
// ----------------------------------------------------------------------

/** The failed-job triage list plus both counts (hero metric + panel). */
export function useFailedJobs(enabled = true) {
  return useQuery({
    queryKey: ['admin-failed-jobs'],
    queryFn: () => api.getFailedJobs(),
    enabled,
  });
}

/** Unique users with recorded activity in the trailing week. */
export function useActiveUsersStat(enabled = true) {
  return useQuery({
    queryKey: ['admin-active-users'],
    queryFn: () => api.getActiveUsersStat(),
    enabled,
  });
}

/** Total storage the org's documents occupy. */
export function useStorageUsedStat(enabled = true) {
  return useQuery({
    queryKey: ['admin-storage-used'],
    queryFn: () => api.getStorageUsedStat(),
    enabled,
  });
}

/**
 * Retry one failed job.
 *
 * The sweep covers every surface the retry moves: the triage list
 * itself (the job left it), the register and summary (the document
 * re-enters the pipeline as queued), and the review queue (a document
 * that was failed is not reviewable, but its return to the pipeline
 * eventually makes it so).
 */
export function useRetryJob() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api.retryJob(jobId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['admin-failed-jobs'] });
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      void queryClient.invalidateQueries({ queryKey: ['documents-summary'] });
    },
  });
}

/**
 * Retry every currently-failed job as one action (the admin hero button).
 *
 * The mutation takes the job ids as its input (the component passes the
 * list it already holds) and requeues them in parallel; a partial
 * failure rejects the whole mutation, which is the honest outcome for a
 * button whose contract is "retry failed jobs" — the sweep on success
 * refreshes the panel so only the genuinely un-retryable remain.
 */
export function useRetryAllFailedJobs() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (jobIds: string[]) => {
      await Promise.all(jobIds.map((jobId) => api.retryJob(jobId)));
      return jobIds.length;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['admin-failed-jobs'] });
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      void queryClient.invalidateQueries({ queryKey: ['documents-summary'] });
    },
  });
}

// ----------------------------------------------------------------------
// Phase 12 — the administration surface: users.
//
// No `enabled` flags on the users hooks (unlike the 11.5 admin stats):
// those hooks serve dashboard workspaces mounted for every role, while
// UsersView only renders behind a server guard that already checked the
// capability — a viewer's browser never mounts this code, so the hook
// cannot fire a request the backend would 403. The activity read is the
// exception: it takes `enabled` because it is opened from a row action,
// not by the page itself. (12.6: the settings hooks were removed with
// the feature.)
// ----------------------------------------------------------------------

/**
 * The org's user roster, keyed by filter set.
 *
 * Every distinct (search, role, status) combination caches separately,
 * so retyping back to a previous search is instant; the filters are
 * sent to the backend, which applies them in the WHERE clause — the
 * client never receives a broader list to filter itself.
 */
export function useUsers(
  params: { search?: string; role?: UserCreateRequest['role']; status?: 'active' | 'inactive' } = {},
) {
  const search = params.search ?? '';
  const role = params.role ?? '';
  const status = params.status ?? '';
  return useQuery<UserRecord[], ApiError>({
    queryKey: ['users', search, role, status],
    queryFn: () => api.getUsers(params),
  });
}

/**
 * Invite one user (the invite form's submit).
 *
 * Sweeps the roster and the org audit trail: the invite is itself a
 * trail row, and the audit screen should show it on its next render.
 */
export function useCreateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: UserCreateRequest) => api.createUser(data),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users'] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/**
 * Change one user's role and/or status (the edit modal, the activate
 * action). Same sweep as the invite: both surfaces show the result.
 */
export function useUpdateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, data }: { userId: string; data: UserUpdateRequest }) =>
      api.updateUser(userId, data),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users'] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/**
 * Soft-delete one user (deactivation — the backend keeps the row and
 * every audit fact). Sweeps the roster and the trail like the others.
 */
export function useDeleteUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) => api.deleteUser(userId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users'] });
      void queryClient.invalidateQueries({ queryKey: ['org-audit-logs'] });
    },
  });
}

/**
 * One user's recorded actions, keyed by user, gated by the modal's state.
 *
 * `enabled` follows whether the activity modal is open for this user:
 * the hook stays mounted (rules of hooks) but only fires while the
 * rows are actually on screen.
 */
export function useUserActivity(userId: string, enabled: boolean) {
  return useQuery<AuditLogRecord[], ApiError>({
    queryKey: ['user-activity', userId],
    queryFn: () => api.getUserActivity(userId),
    enabled,
  });
}