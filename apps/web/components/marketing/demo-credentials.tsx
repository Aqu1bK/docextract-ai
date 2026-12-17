// docextract-ai/apps/web/components/marketing/demo-credentials.tsx

import { CopyButton } from '@/components/ui/copy-button';

/**
 * DemoCredentials — the four public demo logins, one card per role.
 *
 * These are the README's published demo credentials (deliberately public
 * — the hosted demo runs on synthetic data in mock mode), so copying
 * them is the intended flow, not a leak.
 */
const DEMO_USERS = [
  { role: 'Admin', email: 'admin@demo.docextract.ai', password: 'DemoAdmin123!' },
  { role: 'Reviewer', email: 'reviewer@demo.docextract.ai', password: 'DemoReviewer123!' },
  { role: 'Uploader', email: 'uploader@demo.docextract.ai', password: 'DemoUploader123!' },
  { role: 'Viewer', email: 'viewer@demo.docextract.ai', password: 'DemoViewer123!' },
] as const;

function CredentialRow({ name, value }: { name: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <div className="min-w-0">
        <p className="text-[11px] uppercase tracking-wide text-ink-muted">{name}</p>
        <p className="truncate font-mono text-xs text-ink">{value}</p>
      </div>
      <CopyButton value={value} label={`Copy ${name.toLowerCase()}`} />
    </div>
  );
}

export function DemoCredentials() {
  return (
    <section aria-labelledby="demo-heading" className="border-t border-rule px-6 py-16">
      <div className="mx-auto max-w-6xl">
        <h2
          id="demo-heading"
          className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl"
        >
          Try every role on the hosted demo
        </h2>
        <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-muted">
          The demo runs in mock mode on synthetic data — no real documents, no API calls.
          Each role sees exactly the surfaces its job needs.
        </p>
        <div className="mt-8 grid gap-px border border-rule bg-rule sm:grid-cols-2 lg:grid-cols-4">
          {DEMO_USERS.map((user) => (
            <article key={user.role} className="flex flex-col gap-4 bg-paper p-6">
              <h3 className="text-sm font-semibold text-ink">{user.role}</h3>
              <CredentialRow name="Email" value={user.email} />
              <CredentialRow name="Password" value={user.password} />
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
