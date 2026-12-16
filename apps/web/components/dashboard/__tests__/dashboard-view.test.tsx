// docextract-ai/apps/web/components/dashboard/__tests__/dashboard-view.test.tsx

import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { DashboardView } from '@/components/dashboard/dashboard-view';

/**
 * Composition tests for the config-driven dashboard (Phase 11.5).
 *
 * The data layer (@/lib/queries) is mocked per role — the point under
 * test is the *composition*: which hero, which primary action, which
 * table, which zero state each role's config produces. next/link is
 * stubbed to a plain anchor so links assert on href.
 */

type QueryState = {
  data?: unknown;
  isPending: boolean;
  isError: boolean;
  refetch: () => void;
};

const idle = { isPending: false, isError: false, refetch: () => undefined };

const { state } = vi.hoisted(() => ({
  state: {} as Record<string, QueryState>,
}));

vi.mock('@/lib/queries', () => ({
  useDocumentsSummary: () => state.summary,
  useDocuments: () => state.documents,
  useReviewQueue: () => state.queue,
  useFailedJobs: () => state.failedJobs,
  useActiveUsersStat: () => state.activeUsers,
  useStorageUsedStat: () => state.storage,
  useRetryAllFailedJobs: () => ({ mutate: vi.fn(), isPending: false }),
  useRetryJob: () => ({ mutate: vi.fn(), isPending: false }),
}));

vi.mock('next/link', () => {
  // The app imports the default export; expose the stub both ways.
  const Link = ({
    href,
    children,
    ...rest
  }: {
    href: string;
    children: React.ReactNode;
    [key: string]: unknown;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  );
  return { Link, default: Link };
});

const summaryData = {
  total: 10,
  in_pipeline: 3,
  awaiting_review: 5,
  approved: 2,
  failed: 1,
  by_status: {},
};

const documentsData = {
  items: [
    {
      id: 'doc-1',
      filename: 'invoice-01.pdf',
      content_type: 'application/pdf',
      status: 'approved' as const,
      page_count: 2,
      sha256: 'a'.repeat(64),
      size_bytes: 1024,
      created_at: '2026-12-07T14:30:00Z',
    },
  ],
  total: 1,
  page: 1,
  page_size: 5,
  total_pages: 1,
};

const queueData = {
  documents: [
    {
      id: 'doc-9',
      file_name: 'receipt-09.pdf',
      content_type: 'application/pdf',
      status: 'needs_review',
      page_count: 1,
      sha256: 'b'.repeat(64),
      size_bytes: 2048,
      created_at: '2026-12-08T09:15:00Z',
    },
  ],
  total: 7,
};

const failedJobsData = {
  total: 2,
  failed_last_24h: 1,
  jobs: [
    {
      id: 'job-1',
      document_id: 'doc-1',
      status: 'failed',
      attempts: 3,
      max_attempts: 3,
      error_code: 'EXTRACTION_PROVIDER_FAILED',
      error_message: 'provider boom',
      failed_at: '2026-12-09T18:00:00Z',
      created_at: '2026-12-09T17:00:00Z',
      updated_at: '2026-12-09T18:00:00Z',
    },
  ],
};

beforeEach(() => {
  state.summary = { ...idle, data: summaryData };
  state.documents = { ...idle, data: documentsData };
  state.queue = { ...idle, data: queueData };
  state.failedJobs = { ...idle, data: failedJobsData };
  state.activeUsers = { ...idle, data: { active_users: 4, window_days: 7 } };
  state.storage = { ...idle, data: { total_bytes: 1536, document_count: 10 } };
});

describe('DashboardView — admin workspace', () => {
  it('shows the admin hero: jobs failed in the last 24 hours', () => {
    render(<DashboardView userRoles={['admin']} />);
    expect(screen.getByText(/jobs failed in the last 24 hours/i)).toBeInTheDocument();
    expect(screen.getByText('1')).toBeInTheDocument();
  });

  it('shows the admin stats and formats storage honestly', () => {
    render(<DashboardView userRoles={['admin']} />);
    expect(screen.getByText(/active users \(7d\)/i)).toBeInTheDocument();
    expect(screen.getByText(/storage used/i)).toBeInTheDocument();
    expect(screen.getByText('1.5 KB')).toBeInTheDocument();
  });

  it('shows a Retry primary action that is enabled while jobs have failed', () => {
    render(<DashboardView userRoles={['admin']} />);
    const retry = screen.getByRole('button', { name: 'Retry failed jobs' });
    expect(retry).toBeEnabled();
  });

  it('disables (not hides) Retry when zero jobs have failed — state, not role', () => {
    state.failedJobs = { ...idle, data: { total: 0, failed_last_24h: 0, jobs: [] } };
    render(<DashboardView userRoles={['admin']} />);
    expect(screen.getByRole('button', { name: 'Retry failed jobs' })).toBeDisabled();
  });

  it('shows the failed-jobs panel with its system-healthy zero state', () => {
    state.failedJobs = { ...idle, data: { total: 0, failed_last_24h: 0, jobs: [] } };
    render(<DashboardView userRoles={['admin']} />);
    expect(screen.getByText('System healthy — no failed jobs')).toBeInTheDocument();
  });
});

describe('DashboardView — reviewer workspace', () => {
  it('shows the reviewer hero: documents are waiting for your review', () => {
    render(<DashboardView userRoles={['reviewer']} />);
    expect(screen.getByText(/documents are waiting for your review/i)).toBeInTheDocument();
    expect(screen.getByText('7')).toBeInTheDocument();
  });

  it('offers Start reviewing as the primary action', () => {
    render(<DashboardView userRoles={['reviewer']} />);
    expect(screen.getByRole('link', { name: 'Start reviewing' })).toHaveAttribute('href', '/review');
  });

  it('renders the queue as the default table', () => {
    render(<DashboardView userRoles={['reviewer']} />);
    expect(screen.getByRole('heading', { name: 'Review queue' })).toBeInTheDocument();
    expect(screen.getByText('receipt-09.pdf')).toBeInTheDocument();
  });

  it('shows the queue zero state when the queue is empty', () => {
    state.queue = { ...idle, data: { documents: [], total: 0 } };
    render(<DashboardView userRoles={['reviewer']} />);
    expect(screen.getByText('All caught up — no documents need review')).toBeInTheDocument();
  });

  it('never renders the admin-only panel or retry button', () => {
    render(<DashboardView userRoles={['reviewer']} />);
    expect(screen.queryByRole('region', { name: /failed jobs/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /retry/i })).not.toBeInTheDocument();
  });
});

describe('DashboardView — uploader workspace', () => {
  it('shows the intake hero and the Upload primary action', () => {
    render(<DashboardView userRoles={['uploader']} />);
    expect(screen.getByText(/your documents in the pipeline/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Upload' })).toHaveAttribute('href', '/upload');
  });

  it('tracks the uploader’s own failed uploads as a secondary metric', () => {
    render(<DashboardView userRoles={['uploader']} />);
    expect(screen.getByText(/failed uploads/i)).toBeInTheDocument();
  });

  it('shows the intake zero state when the register is empty', () => {
    state.documents = { ...idle, data: { ...documentsData, items: [], total: 0 } };
    render(<DashboardView userRoles={['uploader']} />);
    expect(screen.getByText('Your intake queue is clear')).toBeInTheDocument();
  });
});

describe('DashboardView — viewer workspace', () => {
  it('shows the approved hero and the approved table', () => {
    render(<DashboardView userRoles={['viewer']} />);
    // Exact (case-sensitive) match: the hero tile's label, not the heading.
    expect(screen.getByText('approved documents')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Approved documents' })).toBeInTheDocument();
  });

  it('renders no primary action at all (hide, not disable)', () => {
    render(<DashboardView userRoles={['viewer']} />);
    expect(screen.queryByRole('button', { name: /retry|upload/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Upload' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Start reviewing' })).not.toBeInTheDocument();
  });

  it('shows the approved zero state when nothing is approved', () => {
    state.documents = { ...idle, data: { ...documentsData, items: [], total: 0 } };
    render(<DashboardView userRoles={['viewer']} />);
    expect(screen.getByText('Nothing approved yet')).toBeInTheDocument();
  });
});

describe('DashboardView — the coming-soon notice', () => {
  it('surfaces the toast the Users/Settings redirects land on', () => {
    render(<DashboardView userRoles={['viewer']} notice="coming-soon" />);
    expect(screen.getByText('Coming soon')).toBeInTheDocument();
  });
});
