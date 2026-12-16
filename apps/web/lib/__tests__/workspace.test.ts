// docextract-ai/apps/web/lib/__tests__/workspace.test.ts

import { describe, expect, it } from 'vitest';

import { getWorkspaceConfig, metricValue } from '@/lib/workspace';

describe('getWorkspaceConfig() — precedence', () => {
  it('selects the admin workspace for the admin role', () => {
    expect(getWorkspaceConfig(['admin']).role).toBe('admin');
  });

  it('selects the reviewer workspace for the reviewer role', () => {
    expect(getWorkspaceConfig(['reviewer']).role).toBe('reviewer');
  });

  it('selects the uploader workspace for the uploader role', () => {
    expect(getWorkspaceConfig(['uploader']).role).toBe('uploader');
  });

  it('selects the viewer workspace for the viewer role', () => {
    expect(getWorkspaceConfig(['viewer']).role).toBe('viewer');
  });

  it('gives multi-role users the biggest job they hold (most permissive wins)', () => {
    expect(getWorkspaceConfig(['admin', 'viewer']).role).toBe('admin');
    expect(getWorkspaceConfig(['reviewer', 'uploader']).role).toBe('reviewer');
    expect(getWorkspaceConfig(['uploader', 'viewer']).role).toBe('uploader');
  });

  it('falls back to the viewer workspace for callers with no known roles', () => {
    expect(getWorkspaceConfig([]).role).toBe('viewer');
    expect(getWorkspaceConfig(['signed-in']).role).toBe('viewer');
  });
});

describe('workspace configs — the Phase 11.5 spec', () => {
  it('admin: hero is failed jobs in the last 24 hours, with a retry action and the failed-jobs panel', () => {
    const config = getWorkspaceConfig(['admin']);
    expect(config.heroMetric.key).toBe('failed_last_24h');
    expect(config.heroMetric.label).toBe('jobs failed in the last 24 hours');
    expect(config.primaryAction).toMatchObject({ kind: 'retry-failed-jobs', capability: 'jobs:retry' });
    expect(config.panel?.kind).toBe('failed-jobs');
    expect(config.table.source).toBe('documents');
  });

  it('reviewer: hero is the queue count, action is Start reviewing, table is the queue', () => {
    const config = getWorkspaceConfig(['reviewer']);
    expect(config.heroMetric.key).toBe('queue_total');
    expect(config.heroMetric.label).toBe('documents are waiting for your review');
    expect(config.primaryAction).toMatchObject({
      label: 'Start reviewing',
      href: '/review',
      capability: 'documents:view_queue',
    });
    expect(config.table.source).toBe('queue');
    expect(config.table.emptyState.title).toBe('All caught up — no documents need review');
  });

  it('uploader: hero is own pipeline, action is Upload, failed uploads is a secondary metric', () => {
    const config = getWorkspaceConfig(['uploader']);
    expect(config.heroMetric.key).toBe('in_pipeline');
    expect(config.primaryAction).toMatchObject({
      label: 'Upload',
      href: '/upload',
      capability: 'documents:upload',
    });
    expect(config.secondaryMetrics.map((metric) => metric.key)).toEqual([
      'total',
      'awaiting_review',
      'failed',
    ]);
    expect(config.table.emptyState.title).toBe('Your intake queue is clear');
  });

  it('viewer: hero is approved documents and there is no primary action at all', () => {
    const config = getWorkspaceConfig(['viewer']);
    expect(config.heroMetric.key).toBe('approved');
    expect(config.primaryAction).toBeUndefined();
    expect(config.panel).toBeUndefined();
    expect(config.table.emptyState.title).toBe('Nothing approved yet');
  });

  it('every role has its own headline sentence', () => {
    const headlines = new Set(
      ['admin', 'reviewer', 'uploader', 'viewer'].map(
        (role) => getWorkspaceConfig([role]).headline,
      ),
    );
    expect(headlines.size).toBe(4);
  });
});

describe('metricValue() — resolution against fetched data', () => {
  const data = {
    summary: { total: 10, in_pipeline: 3, awaiting_review: 5, approved: 2, failed: 1 },
    queue: { total: 7 },
    failedJobs: { total: 4, failed_last_24h: 2 },
    activeUsers: { active_users: 6 },
    storage: { total_bytes: 1536 },
  };

  it('resolves summary metrics from the summary read', () => {
    expect(metricValue({ key: 'total', source: 'summary', label: '' }, data)).toBe(10);
    expect(metricValue({ key: 'awaiting_review', source: 'summary', label: '' }, data)).toBe(5);
    expect(metricValue({ key: 'failed', source: 'summary', label: '' }, data)).toBe(1);
  });

  it('resolves the queue hero from the queue total', () => {
    expect(metricValue({ key: 'queue_total', source: 'queue', label: '' }, data)).toBe(7);
  });

  it('resolves admin metrics from the admin stats', () => {
    expect(metricValue({ key: 'failed_last_24h', source: 'failed-jobs', label: '' }, data)).toBe(2);
    expect(metricValue({ key: 'active_users', source: 'active-users', label: '' }, data)).toBe(6);
    expect(metricValue({ key: 'storage_bytes', source: 'storage', label: '' }, data)).toBe(1536);
  });

  it('returns null while the source has no data (the tile renders "—")', () => {
    expect(metricValue({ key: 'total', source: 'summary', label: '' }, {})).toBeNull();
    // Other sources having data does not help a metric its own source lacks.
    expect(
      metricValue({ key: 'failed_last_24h', source: 'failed-jobs', label: '' }, {
        queue: { total: 1 },
      }),
    ).toBeNull();
  });
});
