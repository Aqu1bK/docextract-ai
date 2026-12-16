// docextract-ai/apps/web/components/dashboard/dashboard-view.tsx

'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { FailedJobsPanel } from '@/components/dashboard/failed-jobs-panel';
import { DefaultTable, type TableRow } from '@/components/dashboard/default-table';
import { HeroKPI, KpiSkeleton, SecondaryKPI } from '@/components/dashboard/kpi';
import { can } from '@/lib/permissions';
import {
  useActiveUsersStat,
  useDocuments,
  useDocumentsSummary,
  useFailedJobs,
  useReviewQueue,
  useRetryAllFailedJobs,
  useStorageUsedStat,
} from '@/lib/queries';
import {
  getWorkspaceConfig,
  metricValue,
  type MetricSource,
  type WorkspaceConfig,
} from '@/lib/workspace';

/**
 * DashboardView — the workspace's front page, one shell, four jobs (Phase 11.5).
 *
 * Before 11.5 this component rendered one fixed dashboard for every
 * role. Now it renders whatever the caller's workspace config declares:
 * a KPI band (one hero + secondary tiles), a default table, and the
 * optional admin panel — `getWorkspaceConfig` picks the config by
 * capability, and this file contains no role branches and no per-role
 * JSX. All numbers come server-computed (the summary is scoped by the
 * backend per role; the admin stats are admin endpoints), never
 * aggregated client-side.
 *
 * Query gating follows TanStack v5's `enabled` pattern: hooks are always
 * called (React's rules of hooks), but only the sources the config's
 * metrics actually use ever fire — a reviewer's dashboard never sends a
 * request the backend would 403.
 *
 * Hide vs. disable is deliberate (NN/g): the primary action is not
 * rendered for roles that can never use it (a viewer has no CTA), while
 * the admin's retry button is rendered but disabled when there is
 * nothing to retry — the admin CAN retry; today there is nothing to.
 *
 * Numerals render in the mono font (machine facts, not prose). Loading
 * states are skeletons in the real shapes so the layout never jumps.
 */

const DASHBOARD_TABLE_LIMIT = 5;

/** Toast copy (Phase 11.5 microcopy contract; plural for the batch retry). */
const RETRY_ALL_SUCCESS_TOAST = 'Jobs requeued — processing will restart shortly';
const COMING_SOON_TOAST = 'Coming soon';
const TOAST_VISIBLE_MS = 4000;

export interface DashboardViewProps {
  /** The caller's backend roles (GET /auth/me), resolved by the page. */
  userRoles: string[];
  /** Optional notice the page passes from searchParams (?notice=coming-soon). */
  notice?: 'coming-soon';
}

/** Toast with the same shape every surface uses; auto-dismisses. */
function Toast({ message }: { message: string }) {
  return (
    <p
      role="status"
      aria-live="polite"
      className="animate-fade-rise border border-rule bg-paper-muted px-4 py-2 text-sm text-ink"
    >
      {message}
    </p>
  );
}

export function DashboardView({ userRoles, notice }: DashboardViewProps) {
  const config = getWorkspaceConfig(userRoles);

  // Which queries this workspace actually shows — the config decides,
  // so no role ever fires (and 403s on) an endpoint its job never reads.
  const needsSource = (source: MetricSource | 'documents' | 'queue') =>
    config.heroMetric.source === source ||
    config.secondaryMetrics.some((metric) => metric.source === source) ||
    config.table.source === source ||
    (config.panel?.kind === 'failed-jobs' && source === 'failed-jobs');

  const summary = useDocumentsSummary();
  const documents = useDocuments({ page: 1, pageSize: DASHBOARD_TABLE_LIMIT });
  const queue = useReviewQueue(0, DASHBOARD_TABLE_LIMIT, needsSource('queue'));
  const failedJobs = useFailedJobs(needsSource('failed-jobs'));
  const activeUsers = useActiveUsersStat(needsSource('active-users'));
  const storage = useStorageUsedStat(needsSource('storage'));
  const retryAll = useRetryAllFailedJobs();

  // The coming-soon toast Users/Settings redirects land on; auto-dismisses.
  const [toast, setToast] = useState<string | null>(
    notice === 'coming-soon' ? COMING_SOON_TOAST : null,
  );
  useEffect(() => {
    if (toast === null) return;
    const timer = setTimeout(() => setToast(null), TOAST_VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [toast]);

  const data = {
    summary: summary.data,
    queue: queue.data,
    failedJobs: failedJobs.data,
    activeUsers: activeUsers.data,
    storage: storage.data,
  };

  const bandPending =
    (needsSource('summary') && summary.isPending) ||
    (needsSource('queue') && queue.isPending) ||
    (needsSource('failed-jobs') && failedJobs.isPending) ||
    (needsSource('active-users') && activeUsers.isPending) ||
    (needsSource('storage') && storage.isPending);

  // The default table's rows, whichever source feeds it.
  const tableQuery = config.table.source === 'queue' ? queue : documents;
  const rows: TableRow[] =
    config.table.source === 'queue'
      ? (queue.data?.documents ?? []).map((document) => ({
          id: document.id,
          filename: document.file_name,
          status: document.status,
          created_at: document.created_at,
        }))
      : (documents.data?.items ?? []).map((document) => ({
          id: document.id,
          filename: document.filename,
          status: document.status,
          created_at: document.created_at,
        }));

  const failedJobCount = failedJobs.data?.jobs.length ?? 0;
  const showPanel = config.panel !== undefined && can(userRoles, 'jobs:retry');
  const showPrimaryAction = config.primaryAction !== undefined &&
    can(userRoles, config.primaryAction.capability);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
          <p className="mt-1 text-sm text-ink-muted">{config.headline}</p>
        </div>

        {showPrimaryAction && config.primaryAction !== undefined && (
          <PrimaryAction
            config={config}
            failedJobCount={failedJobCount}
            failedJobsPending={failedJobs.isPending}
            retryPending={retryAll.isPending}
            onRetryAll={() =>
              retryAll.mutate(
                (failedJobs.data?.jobs ?? []).map((job) => job.id),
                { onSuccess: () => setToast(RETRY_ALL_SUCCESS_TOAST) },
              )
            }
          />
        )}
      </header>

      {toast !== null && <Toast message={toast} />}

      <div
        className="grid grid-cols-2 gap-4 lg:grid-cols-4"
        aria-busy={bandPending}
        aria-label="Workspace metrics"
      >
        {bandPending ? (
          <KpiSkeleton count={1 + config.secondaryMetrics.length} />
        ) : (
          <>
            <HeroKPI
              label={config.heroMetric.label}
              value={metricValue(config.heroMetric, data)}
              href={config.heroMetric.href}
              format={config.heroMetric.format}
            />
            {config.secondaryMetrics.map((metric) => (
              <SecondaryKPI
                key={metric.key}
                label={metric.label}
                value={metricValue(metric, data)}
                href={metric.href}
                format={metric.format}
              />
            ))}
          </>
        )}
      </div>

      <DefaultTable
        title={config.table.title}
        rows={rows}
        loading={tableQuery.isPending}
        error={tableQuery.isError}
        onRetry={() => tableQuery.refetch()}
        empty={config.table.emptyState}
        seeAllHref={config.table.seeAllHref}
        expectedRows={DASHBOARD_TABLE_LIMIT}
      />

      {showPanel && <FailedJobsPanel />}
    </div>
  );
}

/**
 * The config's primary action: a link to the role's next step, or the
 * admin's batch retry. Selected by the config's `kind`, never by a role
 * check. The retry button is disabled — not hidden — while there are
 * zero failed jobs: the admin can always retry; the state is what is
 * empty (hide-vs-disable: role-gated things disappear, state-gated
 * things gray out).
 */
function PrimaryAction({
  config,
  failedJobCount,
  failedJobsPending,
  retryPending,
  onRetryAll,
}: {
  config: WorkspaceConfig;
  failedJobCount: number;
  failedJobsPending: boolean;
  retryPending: boolean;
  onRetryAll: () => void;
}) {
  const action = config.primaryAction;
  if (action === undefined) return null;

  if (action.kind === 'retry-failed-jobs') {
    return (
      <button
        type="button"
        disabled={failedJobsPending || failedJobCount === 0 || retryPending}
        onClick={onRetryAll}
        className="shrink-0 bg-accent px-4 py-2 text-sm text-paper transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:bg-paper-muted disabled:text-ink-muted disabled:hover:bg-paper-muted"
      >
        {retryPending ? 'Retrying…' : action.label}
      </button>
    );
  }

  return (
    <Link
      href={action.href ?? '/dashboard'}
      className="shrink-0 bg-accent px-4 py-2 text-sm text-paper transition-colors hover:bg-accent-hover"
    >
      {action.label}
    </Link>
  );
}
