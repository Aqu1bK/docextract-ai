// docextract-ai/apps/web/app/(marketing)/layout.tsx

import type { Metadata } from 'next';

/**
 * Marketing layout — the shell-free wrapper for the landing page and the
 * setup guide. Deliberately minimal: no auth guard (a visitor must be
 * able to read both without an account), no AppShell, no session read.
 * The root layout above already provides fonts, theme, and the toaster.
 */
export const metadata: Metadata = {
  title: {
    template: '%s | DocExtract AI',
    default: 'DocExtract AI — document extraction with human review',
  },
};

export default function MarketingLayout({ children }: { children: React.ReactNode }) {
  return <div className="min-h-dvh bg-paper text-ink">{children}</div>;
}
