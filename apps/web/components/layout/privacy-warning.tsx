import { ShieldAlert } from 'lucide-react';
import { env } from '@/lib/env';

/**
 * Privacy warning shown on the login page when demo mode is active.
 *
 * Public demo + open upload = someone WILL eventually try to upload a real
 * document with real PII. We cannot prevent that from the login screen, but
 * we can warn before they sign in. It renders only when
 * NEXT_PUBLIC_DEMO_MODE === 'true' (hosted demo) and never in Local Docker
 * Mode, where demo mode is off and the operator is the data controller.
 *
 * Styling follows the design system's danger semantics (border-danger,
 * text-danger on paper) — same visual family as validation errors, because
 * "do not upload real documents" IS an error-class message.
 */
export function PrivacyWarning() {
  if (!env.demoMode) {
    return null;
  }

  return (
    <div
      role="alert"
      className="mt-6 flex w-full max-w-md items-start gap-3 rounded-lg border border-danger/30 bg-danger/8 p-4 text-sm"
    >
      <ShieldAlert className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
      <p className="text-left leading-relaxed text-ink">
        This is a public demo. Do not upload real documents or personal
        data — everything uploaded is visible to other demo users and is
        deleted when the demo resets.
      </p>
    </div>
  );
}
