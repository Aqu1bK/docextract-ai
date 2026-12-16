// docextract-ai/apps/web/components/users/__tests__/users-view.test.tsx

import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { UsersView } from '@/components/users/users-view';

/**
 * Composition tests for the users surface (Phase 12).
 *
 * The data layer (@/lib/queries) is mocked per scenario — the point
 * under test is the surface's composition: the roster's columns, the
 * self-row rule (no deactivate action on your own row), the invite
 * modal's client-side validation, the server-side filter wiring, and
 * the honest empty state.
 */

type QueryState = {
  data?: unknown;
  isPending: boolean;
  isError: boolean;
  refetch: () => void;
};

const idle = { isPending: false, isError: false, refetch: () => undefined };

const { state } = vi.hoisted(() => ({
  state: {} as Record<string, QueryState & { lastParams?: unknown }>,
}));

const mutateSpies = {
  createUser: vi.fn(),
  updateUser: vi.fn(),
};

vi.mock('@/lib/queries', () => ({
  useUsers: (params?: unknown) => {
    state.users.lastParams = params;
    return state.users;
  },
  useCreateUser: () => ({ mutate: mutateSpies.createUser, isPending: false }),
  useUpdateUser: () => ({ mutate: mutateSpies.updateUser, isPending: false }),
  useDeleteUser: () => ({ mutate: vi.fn(), isPending: false }),
  useUserActivity: () => state.activity,
}));

const CURRENT_USER_ID = 'user-admin';
const OTHER_USER_ID = 'user-viewer';

const rosterData = [
  {
    id: CURRENT_USER_ID,
    email: 'admin@demo.docextract.ai',
    full_name: 'Demo Admin',
    is_active: true,
    roles: ['admin'],
    created_at: '2026-12-01T09:00:00Z',
  },
  {
    id: OTHER_USER_ID,
    email: 'viewer@demo.docextract.ai',
    full_name: 'Demo Viewer',
    is_active: true,
    roles: ['viewer'],
    created_at: '2026-12-02T09:00:00Z',
  },
];

beforeEach(() => {
  mutateSpies.createUser.mockClear();
  mutateSpies.updateUser.mockClear();
  state.users = { ...idle, data: rosterData };
  state.activity = { ...idle, data: [] };
});

describe('UsersView — the roster', () => {
  it('renders the table with its four columns and one row per member', () => {
    render(<UsersView currentUserId={CURRENT_USER_ID} />);

    // Scoped to column headers: the filter bar's labels ("Role",
    // "Status") use the same words as the table's columns.
    expect(screen.getByRole('columnheader', { name: 'Full Name' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Email' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Role' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Status' })).toBeInTheDocument();

    expect(screen.getByText('Demo Admin')).toBeInTheDocument();
    expect(screen.getByText('admin@demo.docextract.ai')).toBeInTheDocument();
    expect(screen.getByText('Demo Viewer')).toBeInTheDocument();
  });

  it('marks the current user’s own row with (you)', () => {
    render(<UsersView currentUserId={CURRENT_USER_ID} />);
    expect(screen.getByText('(you)')).toBeInTheDocument();
  });

  it('hides Deactivate on the caller’s own row and offers it on others', () => {
    render(<UsersView currentUserId={CURRENT_USER_ID} />);

    const rows = screen.getAllByRole('row');
    const selfRow = rows.find((row) => within(row).queryByText('Demo Admin') !== null);
    const otherRow = rows.find((row) => within(row).queryByText('Demo Viewer') !== null);
    expect(selfRow).toBeDefined();
    expect(otherRow).toBeDefined();

    // The one rule the surface enforces visually: you cannot remove you.
    expect(within(selfRow!).queryByText('Deactivate')).not.toBeInTheDocument();
    expect(within(otherRow!).queryByText('Deactivate')).toBeInTheDocument();
  });

  it('renders the search-honest empty state when no user matches', () => {
    state.users = { ...idle, data: [] };
    render(<UsersView currentUserId={CURRENT_USER_ID} />);
    expect(screen.getByText('No users match your filters')).toBeInTheDocument();
  });

  it('sends the role filter to the query as a server-side parameter', () => {
    render(<UsersView currentUserId={CURRENT_USER_ID} />);

    const roleFilter = screen.getByLabelText('Role');
    fireEvent.change(roleFilter, { target: { value: 'viewer' } });

    expect(state.users.lastParams).toMatchObject({ role: 'viewer' });
  });
});

describe('UsersView — the invite modal', () => {
  it('opens from the header button and validates before submitting', () => {
    render(<UsersView currentUserId={CURRENT_USER_ID} />);

    fireEvent.click(screen.getByRole('button', { name: 'Invite user' }));

    // Submit empty: the form explains itself instead of calling the API.
    fireEvent.click(screen.getByRole('button', { name: 'Add user' }));
    expect(
      screen.getByText('Enter an email address like name@company.com'),
    ).toBeInTheDocument();
    expect(screen.getByText('Enter the new member’s name')).toBeInTheDocument();
    expect(mutateSpies.createUser).not.toHaveBeenCalled();
  });

  it('submits the validated form through the create mutation', () => {
    render(<UsersView currentUserId={CURRENT_USER_ID} />);

    fireEvent.click(screen.getByRole('button', { name: 'Invite user' }));
    // Scoped to the dialog: the page behind it has its own "Role" label.
    const dialog = screen.getByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText('Email'), {
      target: { value: 'ada@demo.docextract.ai' },
    });
    fireEvent.change(within(dialog).getByLabelText('Full name'), {
      target: { value: 'Ada Lovelace' },
    });
    fireEvent.change(within(dialog).getByLabelText('Role'), { target: { value: 'reviewer' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add user' }));

    expect(mutateSpies.createUser).toHaveBeenCalledWith(
      { email: 'ada@demo.docextract.ai', full_name: 'Ada Lovelace', role: 'reviewer' },
      expect.objectContaining({ onSuccess: expect.any(Function), onError: expect.any(Function) }),
    );
  });
});

describe('UsersView — the edit modal', () => {
  it('opens from a row action and submits the chosen role', () => {
    render(<UsersView currentUserId={CURRENT_USER_ID} />);

    const rows = screen.getAllByRole('row');
    const otherRow = rows.find((row) => within(row).queryByText('Demo Viewer') !== null);
    fireEvent.click(within(otherRow!).getByText('Edit role'));

    fireEvent.change(screen.getByLabelText('New role'), { target: { value: 'uploader' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save role' }));

    expect(mutateSpies.updateUser).toHaveBeenCalledWith(
      { userId: OTHER_USER_ID, data: { role: 'uploader' } },
      expect.objectContaining({ onSuccess: expect.any(Function), onError: expect.any(Function) }),
    );
  });
});
