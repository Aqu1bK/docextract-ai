// docextract-ai/apps/web/components/users/invite-user-modal.tsx

'use client';

import { useState, type FormEvent } from 'react';

import { ModalShell } from '@/components/users/modal-shell';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import type { UserRole } from '@/lib/api';

/**
 * InviteUserModal — the invite form (Phase 12).
 *
 * Client-side validation mirrors the backend's boundary rules (email
 * syntax, non-empty name) so the form explains itself before the
 * round-trip; the backend re-validates everything anyway, because a
 * client check is UX, not security. The role select carries the four
 * roles the seed defines, with the one-line job summary each person
 * would recognize from the login screen.
 *
 * "Invite" is honest copy for what this does: it creates the person's
 * workspace record (and their first role). The Supabase auth account is
 * provisioned beside the API — the same pairing the demo seed
 * documents — so the description says when sign-in becomes possible
 * rather than implying a magic email has already gone out.
 */

/** The one-line job summary shown under each role option. */
const ROLE_SUMMARIES: Record<UserRole, string> = {
  admin: 'Manages users and system settings',
  reviewer: 'Reviews and approves extractions',
  uploader: 'Uploads documents for extraction',
  viewer: 'Reads approved documents and exports',
};

/** The roles a new member can start with, in the menu's display order. */
const ROLE_OPTIONS: UserRole[] = ['viewer', 'uploader', 'reviewer', 'admin'];

/** The same syntax contract the backend's schema enforces. */
const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export interface InviteUserModalProps {
  onClose: () => void;
  /** Called with the validated form; the parent owns the mutation. */
  onSubmit: (data: { email: string; full_name: string; role: UserRole }) => void;
  /** True while the create request is in flight (disables submit). */
  pending: boolean;
}

export function InviteUserModal({ onClose, onSubmit, pending }: InviteUserModalProps) {
  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [role, setRole] = useState<UserRole>('viewer');
  const [errors, setErrors] = useState<{ email?: string; full_name?: string }>({});

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // Validate before submitting: the inline messages are the form's
    // own explanation, not a reimplementation of the server's rules.
    const nextErrors: { email?: string; full_name?: string } = {};
    if (!EMAIL_PATTERN.test(email)) {
      nextErrors.email = 'Enter an email address like name@company.com';
    }
    if (fullName.trim() === '') {
      nextErrors.full_name = 'Enter the new member’s name';
    }
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    onSubmit({ email: email.trim(), full_name: fullName.trim(), role });
  }

  return (
    <ModalShell
      title="Invite user"
      description="Creates the new member's workspace record and assigns their first role. They can sign in once their account is provisioned."
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <div className="space-y-1.5">
          <Label htmlFor="invite-email">Email</Label>
          <Input
            id="invite-email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            aria-invalid={errors.email !== undefined}
            aria-describedby={errors.email !== undefined ? 'invite-email-error' : undefined}
            placeholder="name@company.com"
          />
          {errors.email !== undefined && (
            <p id="invite-email-error" className="text-xs text-ink-muted">
              {errors.email}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="invite-name">Full name</Label>
          <Input
            id="invite-name"
            value={fullName}
            onChange={(event) => setFullName(event.target.value)}
            aria-invalid={errors.full_name !== undefined}
            aria-describedby={errors.full_name !== undefined ? 'invite-name-error' : undefined}
            placeholder="Ada Lovelace"
          />
          {errors.full_name !== undefined && (
            <p id="invite-name-error" className="text-xs text-ink-muted">
              {errors.full_name}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="invite-role">Role</Label>
          {/* Native select: keyboard-navigable and screen-reader-labeled
              without a JS widget — the same choice the login form made. */}
          <select
            id="invite-role"
            value={role}
            onChange={(event) => setRole(event.target.value as UserRole)}
            className="h-10 w-full border border-rule bg-paper px-3 text-sm text-ink"
          >
            {ROLE_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option} — {ROLE_SUMMARIES[option]}
              </option>
            ))}
          </select>
        </div>

        <div className="flex justify-end gap-2 border-t border-rule pt-4">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={pending}>
            {pending ? 'Adding…' : 'Add user'}
          </Button>
        </div>
      </form>
    </ModalShell>
  );
}
