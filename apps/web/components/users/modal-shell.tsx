// docextract-ai/apps/web/components/users/modal-shell.tsx

'use client';

import { useEffect, type ReactNode } from 'react';

/**
 * ModalShell — the shared dialog frame for the users surface (Phase 12).
 *
 * Three modals live on this surface (invite, edit role, activity), and
 * the frame they share is exactly the part that must not drift between
 * copies: focusable container, `role="dialog"` + `aria-modal`, Escape
 * closes, and a backdrop click dismisses. The project ships zero Radix
 * (Phase 9A gate), so this is the native-elements version of the
 * pattern — same contract the login form's toasts established, in a
 * shape three callers can reuse instead of three private copies.
 *
 * What it deliberately does NOT own: content and submit behavior. Each
 * modal's body stays with its feature, because a generic modal manager
 * is the kind of speculative abstraction this codebase avoids.
 */
export interface ModalShellProps {
  /** The dialog's accessible name — also rendered as its heading. */
  title: string;
  /** One line of context under the title, in the modal's own voice. */
  description?: string;
  /** Escape/backdrop dismiss — pass a no-op for required dialogs. */
  onClose: () => void;
  children: ReactNode;
}

export function ModalShell({ title, description, onClose, children }: ModalShellProps) {
  // Keyboard dismissal is part of the frame, not the caller's job: a
  // dialog that only closes on its button strands keyboard users.
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
      // The backdrop is the second dismissal affordance; clicking the
      // dialog itself must not close it.
      onClick={onClose}
      data-testid="modal-backdrop"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
        className="w-full max-w-md border border-ink bg-paper"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="border-b border-rule px-6 py-4">
          <h2 id="modal-title" className="text-base font-semibold text-ink">
            {title}
          </h2>
          {description !== undefined && (
            <p className="mt-1 text-sm leading-relaxed text-ink/60">{description}</p>
          )}
        </div>
        <div className="px-6 py-4">{children}</div>
      </div>
    </div>
  );
}
