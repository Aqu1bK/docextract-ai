// docextract-ai/apps/web/components/dashboard/__tests__/empty-state.test.tsx

import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { EmptyState } from '@/components/dashboard/empty-state';

/**
 * EmptyState tests — the honest-zero contract (Phase 11.5).
 *
 * Every surface's empty state must say what is absent in that surface's
 * own words (title always; the one-sentence body only when the surface
 * has something to promise). A generic "No data" renders nowhere.
 */
describe('EmptyState', () => {
  it('renders the title and the explanatory body', () => {
    render(
      <EmptyState
        title="All caught up"
        body="New documents needing review will appear here."
      />,
    );

    expect(screen.getByText('All caught up')).toBeInTheDocument();
    expect(screen.getByText('New documents needing review will appear here.')).toBeInTheDocument();
  });

  it('renders the title alone when no body is given', () => {
    render(<EmptyState title="No failed jobs in the last 24 hours" />);

    expect(screen.getByText('No failed jobs in the last 24 hours')).toBeInTheDocument();
    // The body paragraph is omitted entirely, not rendered empty.
    expect(screen.getByText('No failed jobs in the last 24 hours').parentElement?.children).toHaveLength(
      1,
    );
  });
});
