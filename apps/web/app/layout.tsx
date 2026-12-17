import type { Metadata } from 'next';
import { Toaster } from 'sonner';

import { Providers } from '@/components/providers';
import { fontMono, fontSans } from '@/lib/fonts';
import './globals.css';

export const metadata: Metadata = {
  title: {
    template: '%s | DocExtract AI',
    default: 'DocExtract AI',
  },
  description: 'Document extraction and human review platform.',
};

/**
 * Root layout — the document skeleton shared by every route.
 *
 * Fonts load here via lib/fonts.ts, whose fontSans/fontMono attach the
 * --font-inter / --font-jetbrains-mono variables that globals.css's
 * @theme inline block binds to the font-sans / font-mono utilities (the
 * provenance typography contract: Inter = human, JetBrains Mono =
 * machine). Self-hosted via next/font — no runtime Google request, no
 * CLS. The Providers component is the boundary for client-only state
 * (TanStack Query's QueryClient, created lazily per browser session).
 * The Toaster is mounted once at the root so any screen can surface
 * toasts without its own <Toaster /> instance.
 *
 * Route-group layouts below this (`(app)/layout.tsx`,
 * `(marketing)/layout.tsx`) compose inside this one: `(app)` adds the
 * AppShell with the auth guard, `(auth)` and `(marketing)` stay
 * shell-free so the login screen and marketing pages render without
 * chrome.
 */
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={`${fontSans.variable} ${fontMono.variable}`}>
      <body className="min-h-dvh bg-paper font-sans text-ink antialiased">
        <Providers>
          {children}
        </Providers>
        <Toaster
          position="bottom-right"
          toastOptions={{
            className: 'border border-rule bg-paper text-ink',
          }}
        />
      </body>
    </html>
  );
}