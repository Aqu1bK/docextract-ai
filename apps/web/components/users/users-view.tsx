// docextract-ai/apps/web/components/users/users-view.tsx

'use client';

import { useState } from 'react';

import { EmptyState } from '@/components/dashboard/empty-state';
import { InviteUserModal } from '@/components/users/invite-user-modal';
import { ModalShell } from '@/components/users/modal-shell';
import { UsersTable } from '@/components/users/users-table';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import type { UserRecord, UserRole } from '@/lib/api';
import {
  useCreateUser,
  useDeleteUser,
  useUpdateUser,
  useUserActivity,
  useUsers,
} from '@/lib/queries';

/**
 * UsersView — the admin's people surface, client half (Phase 12).
 *
 * Composition over logic: the filters state feeds one hook, the roster
 * renders through UsersTable, the three modals (invite, edit role,
 * activity) are opened by row actions and closed by their own frames.
 * Every mutation's outcome is announced by the aria-live toast — the
 * same microcopy contract the dashboard's toasts follow — with the
 * backend's own message on failure (polite by design, exact by
 * construction).
 *
 * Loading and error states are honest shapes, never blank panels: the
 * skeleton mirrors the row structure, the error offers Try again, and
 * an empty result says what "empty" means here — filters that matched
 * nobody, not a broken page.
 */

/** Toast copy for each action's outcome (success + failure). */
const INVITE_SUCCESS = 'Member added — they can sign in once their account is provisioned';
const ROLE_SUCCESS = 'Role updated';
const DEACTIVATE_SUCCESS = 'Member deactivated — their history is kept';
const ACTIVATE_SUCCESS = 'Member activated';
const TOAST_ERROR_FALLBACK = 'The change could not be saved';

const TOAST_VISIBLE_MS = 4000;

/** ISO timestamp → "Nov 20, 14:32" — the precision a worklist needs. */
function formatTimestamp(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

/** The role choices an edit can end in, in display order. */
const ROLE_OPTIONS: UserRole[] = ['viewer', 'uploader', 'reviewer', 'admin'];

export interface UsersViewProps {
  /** The caller's id: their row hides the deactivate action. */
  currentUserId: string;
}

export function UsersView({ currentUserId }: UsersViewProps) {
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [toast, setToast] = useState<string | null>(null);
  const [showInvite, setShowInvite] = useState(false);
  const [editing, setEditing] = useState<UserRecord | null>(null);
  const [activityUser, setActivityUser] = useState<UserRecord | null>(null);

  const users = useUsers({
    ...(search !== '' ? { search } : {}),
    ...(roleFilter !== '' ? { role: roleFilter as UserRole } : {}),
    ...(statusFilter !== '' ? { status: statusFilter as 'active' | 'inactive' } : {}),
  });
  const createUser = useCreateUser();
  const updateUser = useUpdateUser();
  const deleteUser = useDeleteUser();

  /** One place turns mutation outcomes into the announced toast. */
  function announce(message: string): void {
    setToast(message);
    window.setTimeout(() => setToast(null), TOAST_VISIBLE_MS);
  }

  function announceError(error: unknown): void {
    announce(error instanceof Error && error.message !== '' ? error.message : TOAST_ERROR_FALLBACK);
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Users</h1>
          <p className="mt-1 text-sm text-ink-muted">
            The people in this organization, their roles, and their status.
          </p>
        </div>
        <Button onClick={() => setShowInvite(true)}>Invite user</Button>
      </header>

      {toast !== null && (
        <p
          role="status"
          aria-live="polite"
          className="animate-fade-rise border border-rule bg-paper-muted px-4 py-2 text-sm text-ink"
        >
          {toast}
        </p>
      )}

      {/* Filters: server-side by contract — each change is a new queryKey,
          and the backend applies them in its WHERE clause. */}
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-48 flex-1 space-y-1.5">
          <Label htmlFor="users-search">Search</Label>
          <Input
            id="users-search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Name or email"
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="users-role-filter">Role</Label>
          <select
            id="users-role-filter"
            value={roleFilter}
            onChange={(event) => setRoleFilter(event.target.value)}
            className="h-10 border border-rule bg-paper px-3 text-sm text-ink"
          >
            <option value="">All roles</option>
            {ROLE_OPTIONS.map((role) => (
              <option key={role} value={role}>
                {role}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="users-status-filter">Status</Label>
          <select
            id="users-status-filter"
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value)}
            className="h-10 border border-rule bg-paper px-3 text-sm text-ink"
          >
            <option value="">All statuses</option>
            <option value="active">active</option>
            <option value="inactive">inactive</option>
          </select>
        </div>
      </div>

      {users.isPending ? (
        <div className="border border-rule bg-paper p-4" aria-label="Loading users">
          {Array.from({ length: 4 }, (_, index) => (
            <div key={index} className="mb-2 h-4 w-2/3 bg-paper-muted last:mb-0" aria-hidden />
          ))}
        </div>
      ) : users.isError ? (
        <div className="border border-rule bg-paper px-4 py-6">
          <p className="text-sm text-ink">The roster could not be loaded.</p>
          <button
            type="button"
            onClick={() => users.refetch()}
            className="mt-2 border border-rule bg-paper px-3 py-1.5 text-xs text-ink transition-colors hover:bg-paper-muted"
          >
            Try again
          </button>
        </div>
      ) : (users.data ?? []).length === 0 ? (
        <div className="border border-rule bg-paper">
          <EmptyState
            title="No users match your filters"
            body="Try a different name, email, role, or status."
          />
        </div>
      ) : (
        <div className="border border-rule bg-paper">
          <UsersTable
            users={users.data ?? []}
            currentUserId={currentUserId}
            onEditRole={(user) => setEditing(user)}
            onViewActivity={(user) => setActivityUser(user)}
            onDeactivate={(user) =>
              deleteUser.mutate(user.id, {
                onSuccess: () => announce(DEACTIVATE_SUCCESS),
                onError: announceError,
              })
            }
            onActivate={(user) =>
              updateUser.mutate(
                { userId: user.id, data: { is_active: true } },
                {
                  onSuccess: () => announce(ACTIVATE_SUCCESS),
                  onError: announceError,
                },
              )
            }
          />
        </div>
      )}

      {showInvite && (
        <InviteUserModal
          pending={createUser.isPending}
          onClose={() => setShowInvite(false)}
          onSubmit={(data) =>
            createUser.mutate(data, {
              onSuccess: () => announce(INVITE_SUCCESS),
              onError: announceError,
            })
          }
        />
      )}

      {editing !== null && (
        <EditRoleModal
          user={editing}
          pending={updateUser.isPending}
          onClose={() => setEditing(null)}
          onSubmit={(role) =>
            updateUser.mutate(
              { userId: editing.id, data: { role } },
              {
                onSuccess: () => announce(ROLE_SUCCESS),
                onError: announceError,
              },
            )
          }
        />
      )}

      {activityUser !== null && (
        <ActivityModal user={activityUser} onClose={() => setActivityUser(null)} />
      )}
    </div>
  );
}

/**
 * EditRoleModal — one select, one save.
 *
 * Local to this file: it is the roster's editing affordance, not a
 * shared surface, and it stays three props wide on purpose.
 */
function EditRoleModal({
  user,
  pending,
  onClose,
  onSubmit,
}: {
  user: UserRecord;
  pending: boolean;
  onClose: () => void;
  onSubmit: (role: UserRole) => void;
}) {
  const [role, setRole] = useState<UserRole>((user.roles[0] as UserRole | undefined) ?? 'viewer');

  return (
    <ModalShell
      title="Edit role"
      description={`${user.full_name} currently holds: ${user.roles.join(', ') || 'no role'}.`}
      onClose={onClose}
    >
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit(role);
        }}
        className="space-y-4"
      >
        <div className="space-y-1.5">
          <Label htmlFor="edit-role">New role</Label>
          <select
            id="edit-role"
            value={role}
            onChange={(event) => setRole(event.target.value as UserRole)}
            className="h-10 w-full border border-rule bg-paper px-3 text-sm text-ink"
          >
            {ROLE_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </div>
        <div className="flex justify-end gap-2 border-t border-rule pt-4">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={pending}>
            {pending ? 'Saving…' : 'Save role'}
          </Button>
        </div>
      </form>
    </ModalShell>
  );
}

/**
 * ActivityModal — the person's recorded actions.
 *
 * Reads through the enabled-gated useUserActivity hook, so the query
 * only exists while the modal is open. The rows are the trail's own
 * vocabulary (action + timestamp), newest first, in the mono register
 * the rest of the product uses for machine facts.
 */
function ActivityModal({ user, onClose }: { user: UserRecord; onClose: () => void }) {
  const activity = useUserActivity(user.id, true);

  return (
    <ModalShell
      title={`${user.full_name}'s activity`}
      description="Recorded actions, newest first — the same audit trail the Audit screen shows."
      onClose={onClose}
    >
      <div className="max-h-72 overflow-y-auto">
        {activity.isPending ? (
          <div aria-label="Loading activity">
            {Array.from({ length: 3 }, (_, index) => (
              <div key={index} className="mb-2 h-4 w-2/3 bg-paper-muted last:mb-0" aria-hidden />
            ))}
          </div>
        ) : activity.isError ? (
          <p className="text-sm text-ink">Activity could not be loaded.</p>
        ) : (activity.data ?? []).length === 0 ? (
          <EmptyState title="No recorded activity yet" />
        ) : (
          <ul className="divide-y divide-rule">
            {(activity.data ?? []).map((row) => (
              <li key={row.id} className="flex items-center justify-between gap-4 py-2">
                <span className="font-mono text-xs text-ink">{row.action}</span>
                <span className="font-mono text-xs text-ink-muted">
                  {formatTimestamp(row.created_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="mt-4 flex justify-end border-t border-rule pt-4">
        <Button type="button" variant="outline" onClick={onClose}>
          Close
        </Button>
      </div>
    </ModalShell>
  );
}
