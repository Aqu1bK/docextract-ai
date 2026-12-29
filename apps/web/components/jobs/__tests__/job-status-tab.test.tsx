// docextract-ai/apps/web/components/jobs/__tests__/job-status-tab.test.tsx

import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { JobStatusTab } from '@/components/jobs/job-status-tab';

/**
 * JobStatusTab tests — the per-document re-extract action's visibility
 * matrix (Phase 11.7) and its wiring.
 *
 * The button follows the app's hide pattern and derives its state from
 * two facts: capability (`extractions:edit` — reviewer and admin) and
 * the (job_status, document_status) pair. Hidden mid-pipeline (nothing
 * to retry yet), hidden without the capability, labeled by the job's
 * outcome ("Retry extraction" after a failure, "Re-extract" after a
 * success), hidden when the document's review verdict is closed, and
 * firing the mutation on click. The backend enforces the same rules
 * (JOB_ACTIVE 409), so the button is an honest preview of the server's
 * answer.
 */

type QueryState = { data?: unknown; isPending?: boolean; isError?: boolean; refetch?: () => void };

const { state, reextractMutate } = vi.hoisted(() => ({
  state: { extraction: {} as QueryState },
  reextractMutate: vi.fn(),
}));

vi.mock('@/lib/queries', () => ({
  useExtractionStatus: () => ({
    data: undefined,
    isPending: false,
    isError: false,
    refetch: vi.fn(),
    ...state.extraction,
  }),
  useReextractDocument: () => ({ mutate: reextractMutate, isPending: false }),
}));

const DOC_ID = '30111111-1111-1111-1111-111111111111';

function extractionOf(documentStatus: string, jobStatus: string) {
  return {
    data: {
      document_id: DOC_ID,
      document_status: documentStatus,
      mode: 'mock',
      latest_job:
        jobStatus === 'none'
          ? null
          : {
              status: jobStatus,
              attempts: 1,
              max_attempts: 3,
              error_code: jobStatus === 'failed' ? 'EXTRACTION_PROVIDER_FAILED' : null,
              error_message: jobStatus === 'failed' ? 'upstream timeout' : null,
              completed_at: null,
              last_attempt_at: null,
              scheduled_for: null,
            },
    },
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  } satisfies QueryState;
}

function renderTab(userRoles: string[] = ['admin']) {
  return render(<JobStatusTab documentId={DOC_ID} userRoles={userRoles} />);
}

function reextractButton() {
  // One query matches either label; the tests below assert which label
  // appears via getByRole with the exact name.
  return screen.queryByRole('button', { name: /extraction/i });
}

beforeEach(() => {
  reextractMutate.mockClear();
});

describe('JobStatusTab — the re-extract action', () => {
  it('hides the button mid-pipeline (nothing settled to act on)', () => {
    state.extraction = extractionOf('queued', 'none');
    renderTab();

    expect(screen.getByText('No extraction job yet — extraction starts after the upload is confirmed.')).toBeInTheDocument();
    expect(reextractButton()).not.toBeInTheDocument();
  });

  it('hides the button while the job is running', () => {
    state.extraction = extractionOf('processing', 'running');
    renderTab();

    expect(reextractButton()).not.toBeInTheDocument();
  });

  it('hides the button for a caller without extractions:edit', () => {
    state.extraction = extractionOf('needs_review', 'failed');
    renderTab(['viewer']); // viewer holds no extractions:edit

    expect(reextractButton()).not.toBeInTheDocument();
  });

  it('labels a failed job "Retry extraction"', () => {
    state.extraction = extractionOf('needs_review', 'failed');
    renderTab(['reviewer']);

    expect(screen.getByRole('button', { name: 'Retry extraction' })).toBeInTheDocument();
  });

  it('labels a succeeded job "Re-extract"', () => {
    state.extraction = extractionOf('needs_review', 'succeeded');
    renderTab(['reviewer']);

    expect(screen.getByRole('button', { name: 'Re-extract' })).toBeInTheDocument();
  });

  it('hides the button when the review verdict is closed', () => {
    state.extraction = extractionOf('approved', 'succeeded');
    renderTab(['admin']);

    expect(reextractButton()).not.toBeInTheDocument();
  });

  it('fires the re-extract mutation on click', async () => {
    const user = userEvent.setup();
    state.extraction = extractionOf('needs_review', 'failed');
    renderTab(['admin']);

    await user.click(screen.getByRole('button', { name: 'Retry extraction' }));

    expect(reextractMutate).toHaveBeenCalledTimes(1);
    expect(reextractMutate).toHaveBeenCalledWith(undefined, expect.anything());
  });
});
