// docextract-ai/apps/web/components/layout/__tests__/sidebar.test.tsx

import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { Sidebar } from '@/components/layout/sidebar';

/**
 * Navigation-filtering tests (Phase 11.5): the sidebar renders only the
 * items the caller's capabilities allow — the hide pattern. jsdom does
 * not apply Tailwind's CSS, so "hidden at the collapsed width" labels
 * are still in the DOM and assertable here.
 */

vi.mock('next/navigation', () => ({
  usePathname: () => '/dashboard',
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

const EVERY_ITEM = [
  'Dashboard',
  'Documents',
  'Upload',
  'Review',
  'Exports',
  'Audit',
  'Users',
] as const;

function renderSidebar(userRoles: string[]) {
  render(<Sidebar userEmail="jo@example.com" userRoles={userRoles} />);
}

describe('Sidebar — capability-filtered navigation', () => {
  it('shows the admin every item plus the Administration group', () => {
    renderSidebar(['admin']);
    for (const label of EVERY_ITEM) {
      expect(screen.getByRole('link', { name: label })).toBeInTheDocument();
    }
    expect(screen.getByText('Administration')).toBeInTheDocument();
  });

  it('shows the reviewer its surfaces, hides audit and administration', () => {
    renderSidebar(['reviewer']);
    for (const label of ['Dashboard', 'Documents', 'Upload', 'Review', 'Exports']) {
      expect(screen.getByRole('link', { name: label })).toBeInTheDocument();
    }
    for (const label of ['Audit', 'Users']) {
      expect(screen.queryByRole('link', { name: label })).not.toBeInTheDocument();
    }
    expect(screen.queryByText('Administration')).not.toBeInTheDocument();
  });

  it('shows the uploader intake surfaces, hides review, exports, audit, administration', () => {
    renderSidebar(['uploader']);
    for (const label of ['Dashboard', 'Documents', 'Upload']) {
      expect(screen.getByRole('link', { name: label })).toBeInTheDocument();
    }
    for (const label of ['Review', 'Exports', 'Audit', 'Users']) {
      expect(screen.queryByRole('link', { name: label })).not.toBeInTheDocument();
    }
  });

  it('shows the viewer only reading surfaces', () => {
    renderSidebar(['viewer']);
    for (const label of ['Dashboard', 'Documents']) {
      expect(screen.getByRole('link', { name: label })).toBeInTheDocument();
    }
    for (const label of ['Upload', 'Review', 'Exports', 'Audit', 'Users']) {
      expect(screen.queryByRole('link', { name: label })).not.toBeInTheDocument();
    }
  });

  it('shows a multi-role user the union of their items (reviewer + viewer)', () => {
    renderSidebar(['reviewer', 'viewer']);
    expect(screen.getByRole('link', { name: 'Review' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Documents' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Audit' })).not.toBeInTheDocument();
  });

  it('marks the current route with aria-current', () => {
    renderSidebar(['viewer']);
    expect(screen.getByRole('link', { name: 'Dashboard' })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });
});