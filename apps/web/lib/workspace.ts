// docextract-ai/apps/web/lib/workspace.ts

import { can } from '@/lib/permissions';

/**
 * Workspace configurations — one dashboard, four jobs (Phase 11.5).
 *
 * Before 11.5 every role saw the same four tiles and the same two panels;
 * now the dashboard is config-driven composition: `getWorkspaceConfig`
 * picks the config for the caller's capabilities and `DashboardView`
 * renders whatever the config declares — KPI band, default table, and
 * the optional secondary panel. The component contains no
 * `role === 'x'` branches and no per-role JSX; adding a fifth role is a
 * new config object, not a rewrite of the view.
 *
 * This module is deliberately pure (types + data + two functions, no
 * React, no network) so the composition is unit-testable without
 * mounting anything.
 */

/** Where a KPI's number comes from — the hook that fetches it. */
export type MetricSource =
  | 'summary' // GET /documents/summary (server-side scope per role)
  | 'queue' // GET /review/queue total (org worklist)
  | 'failed-jobs' // GET /admin/jobs/failed (admin triage)
  | 'active-users' // GET /admin/stats/active-users (admin stat)
  | 'storage'; // GET /admin/stats/storage (admin stat)

/** The numbers the KPI band can show. */
export type MetricKey =
  | 'total'
  | 'in_pipeline'
  | 'awaiting_review'
  | 'approved'
  | 'failed'
  | 'queue_total'
  | 'failed_last_24h'
  | 'active_users'
  | 'storage_bytes';

export interface MetricSpec {
  /** The metric's identity — resolved against the data bag by `metricValue`. */
  key: MetricKey;
  /** Which hook supplies the number; also decides which queries run. */
  source: MetricSource;
  /** Tile label, written as the second half of "<value> <label>". */
  label: string;
  /** Optional destination when the tile links to its surface. */
  href?: string;
  /** `bytes` renders 1536 → "1.5 KB"; the default renders the raw number. */
  format?: 'number' | 'bytes';
}

export interface PrimaryActionSpec {
  label: string;
  /** Rendered only when the caller holds this capability (hide pattern). */
  capability: string;
  /** Link actions navigate; the retry action requeues every failed job. */
  kind: 'link' | 'retry-failed-jobs';
  href?: string;
}

export interface TableSpec {
  /** `documents` uses the register (server-side scoped); `queue` the review worklist. */
  source: 'documents' | 'queue';
  title: string;
  /** Copy shown when the table has no rows — role-honest, never generic. */
  emptyState: { title: string; body: string };
  /** "Open …" link target in the table header. */
  seeAllHref: string;
}

export type PanelKind = 'failed-jobs';

export interface WorkspaceConfig {
  /** Which job's workspace this is — matches the capability that selects it. */
  role: 'admin' | 'reviewer' | 'uploader' | 'viewer';
  /** The intro sentence under "Dashboard"; one per job, no templates. */
  headline: string;
  heroMetric: MetricSpec;
  secondaryMetrics: MetricSpec[];
  primaryAction?: PrimaryActionSpec;
  table: TableSpec;
  /** Optional second surface below the table (admin gets failed-job triage). */
  panel?: { kind: PanelKind; title: string };
}

const ADMIN_WORKSPACE: WorkspaceConfig = {
  role: 'admin',
  headline: 'System operations — pipeline health, workload, and storage at a glance.',
  heroMetric: {
    key: 'failed_last_24h',
    source: 'failed-jobs',
    label: 'jobs failed in the last 24 hours',
  },
  secondaryMetrics: [
    { key: 'awaiting_review', source: 'summary', label: 'documents awaiting review', href: '/review' },
    { key: 'active_users', source: 'active-users', label: 'active users (7d)' },
    { key: 'storage_bytes', source: 'storage', label: 'storage used', format: 'bytes' },
  ],
  primaryAction: {
    label: 'Retry failed jobs',
    capability: 'jobs:retry',
    kind: 'retry-failed-jobs',
  },
  table: {
    source: 'documents',
    title: 'All documents',
    seeAllHref: '/documents',
    emptyState: {
      title: 'No documents yet',
      body: 'Documents uploaded to this organization will appear here.',
    },
  },
  panel: { kind: 'failed-jobs', title: 'Failed jobs' },
};

const REVIEWER_WORKSPACE: WorkspaceConfig = {
  role: 'reviewer',
  headline: 'Your review queue — documents waiting for a decision.',
  heroMetric: {
    key: 'queue_total',
    source: 'queue',
    label: 'documents are waiting for your review',
    href: '/review',
  },
  secondaryMetrics: [
    { key: 'in_pipeline', source: 'summary', label: 'your documents in the pipeline' },
    { key: 'approved', source: 'summary', label: 'your documents approved' },
  ],
  primaryAction: {
    label: 'Start reviewing',
    capability: 'documents:view_queue',
    kind: 'link',
    href: '/review',
  },
  table: {
    source: 'queue',
    title: 'Review queue',
    seeAllHref: '/review',
    emptyState: {
      title: 'All caught up — no documents need review',
      body: 'Documents needing a human decision will appear here.',
    },
  },
};

const UPLOADER_WORKSPACE: WorkspaceConfig = {
  role: 'uploader',
  headline: 'Your intake — track your documents through the pipeline.',
  heroMetric: {
    key: 'in_pipeline',
    source: 'summary',
    label: 'your documents in the pipeline',
  },
  secondaryMetrics: [
    { key: 'total', source: 'summary', label: 'your documents' },
    { key: 'awaiting_review', source: 'summary', label: 'awaiting review' },
    { key: 'failed', source: 'summary', label: 'failed uploads' },
  ],
  primaryAction: {
    label: 'Upload',
    capability: 'documents:upload',
    kind: 'link',
    href: '/upload',
  },
  table: {
    source: 'documents',
    title: 'Your documents',
    seeAllHref: '/documents',
    emptyState: {
      title: 'Your intake queue is clear',
      body: 'Upload a PDF to start the extraction pipeline.',
    },
  },
};

const VIEWER_WORKSPACE: WorkspaceConfig = {
  role: 'viewer',
  headline: 'Approved documents — finalized extractions, ready to read.',
  heroMetric: {
    key: 'approved',
    source: 'summary',
    label: 'approved documents',
  },
  secondaryMetrics: [],
  // No primary action: a viewer's job is reading, and "read" is the page itself.
  table: {
    source: 'documents',
    title: 'Approved documents',
    seeAllHref: '/documents',
    emptyState: {
      title: 'Nothing approved yet',
      body: 'Approved documents will appear here once reviewers finish them.',
    },
  },
};

/**
 * Pick the workspace config for the caller's capabilities.
 *
 * Precedence is the same most-permissive-wins order the backend's scope
 * resolution uses (admin > reviewer > uploader > viewer): a multi-role
 * user gets the workspace of the biggest job they hold, so an
 * admin-who-uploads lands on the ops view, not the intake view.
 */
export function getWorkspaceConfig(userRoles: string[]): WorkspaceConfig {
  if (can(userRoles, 'documents:view_all')) return ADMIN_WORKSPACE;
  if (can(userRoles, 'documents:view_queue')) return REVIEWER_WORKSPACE;
  if (can(userRoles, 'documents:upload')) return UPLOADER_WORKSPACE;
  return VIEWER_WORKSPACE;
}

/** The queries the KPI band needs, resolved by DashboardView into this bag. */
export interface MetricData {
  summary?: {
    total: number;
    in_pipeline: number;
    awaiting_review: number;
    approved: number;
    failed: number;
  };
  queue?: { total: number };
  failedJobs?: { total: number; failed_last_24h: number };
  activeUsers?: { active_users: number };
  storage?: { total_bytes: number };
}

/** Resolve one metric spec against the fetched data; null → the tile's "—". */
export function metricValue(spec: MetricSpec, data: MetricData): number | null {
  switch (spec.key) {
    case 'total':
      return data.summary?.total ?? null;
    case 'in_pipeline':
      return data.summary?.in_pipeline ?? null;
    case 'awaiting_review':
      return data.summary?.awaiting_review ?? null;
    case 'approved':
      return data.summary?.approved ?? null;
    case 'failed':
      return data.summary?.failed ?? null;
    case 'queue_total':
      return data.queue?.total ?? null;
    case 'failed_last_24h':
      return data.failedJobs?.failed_last_24h ?? null;
    case 'active_users':
      return data.activeUsers?.active_users ?? null;
    case 'storage_bytes':
      return data.storage?.total_bytes ?? null;
  }
}
