// docextract-ai/apps/web/components/marketing/hero.tsx

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

/**
 * Hero — the ten-second answer: what this is, who it is for, and the one
 * action to take. One primary CTA (live demo — the fastest way to feel
 * the product), one de-emphasized path for people who want their own
 * stack. The panel below is not an image: it is the real review surface
 * rebuilt in HTML/CSS from the actual design tokens, so it renders sharp
 * at every DPR and costs zero bytes of image payload.
 *
 * LIVE_DEMO_URL mirrors the README's Live Demo link (single source: the
 * deployment; this file is the marketing read of it).
 */
const LIVE_DEMO_URL = 'https://docextract-ai-one.vercel.app';

const MOCK_FIELDS = [
  { label: 'Invoice Number', value: 'INV-2026-001', confidence: 0.98 },
  { label: 'Vendor', value: 'Nordwind Logistics GmbH', confidence: 0.96 },
  { label: 'Total Amount', value: '4,120.50 EUR', confidence: 0.64 },
] as const;

export function Hero() {
  return (
    <header className="border-b border-rule px-6 pb-16 pt-14 sm:pt-20">
      <div className="mx-auto max-w-6xl">
        <nav aria-label="Marketing" className="mb-14 flex items-center justify-between">
          <span className="flex items-center gap-3">
            <span
              aria-hidden="true"
              className="flex size-8 items-center justify-center bg-ink font-mono text-sm font-medium text-paper"
            >
              Dx
            </span>
            <span className="text-sm font-semibold tracking-tight text-ink">DocExtract AI</span>
          </span>
          <div className="flex items-center gap-2">
            <Button asChild variant="ghost" size="sm">
              <a href="/setup">Setup guide</a>
            </Button>
            <Button asChild variant="outline" size="sm">
              <a href="/login">Sign in</a>
            </Button>
          </div>
        </nav>

        <div className="max-w-3xl">
          <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-ink-muted">
            AI-powered document extraction
          </p>
          <h1 className="mt-4 text-balance text-4xl font-semibold leading-[1.1] tracking-tight text-ink sm:text-6xl">
            Structured data from messy PDFs — with a human in the loop.
          </h1>
          <p className="mt-6 max-w-2xl text-lg leading-relaxed text-ink-muted">
            Upload invoices, contracts, and bills of lading. Every field comes back with a
            confidence score; low-confidence values go to a reviewer, not straight to your
            spreadsheet. Every decision lands in an audit trail.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild size="lg">
              <a href={LIVE_DEMO_URL} target="_blank" rel="noreferrer">
                Open Live Demo →
              </a>
            </Button>
            <Button asChild variant="outline" size="lg">
              <a href="/setup">Run It Locally</a>
            </Button>
          </div>
        </div>

        <div
          role="img"
          aria-label="Preview of the review interface: extracted invoice fields with confidence scores, one flagged for review"
          className="mx-auto mt-14 max-w-3xl border border-rule bg-paper"
        >
          <div className="flex items-center justify-between border-b border-rule bg-paper-muted px-4 py-2">
            <span className="font-mono text-xs text-ink">invoice-nordwind-q4.pdf</span>
            <Badge variant="status-pending">needs_review</Badge>
          </div>
          <div className="divide-y divide-rule">
            {MOCK_FIELDS.map((field) => (
              <div key={field.label} className="flex items-center justify-between gap-4 px-4 py-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-ink">{field.label}</p>
                  <p className="truncate font-mono text-sm text-ink-muted">{field.value}</p>
                </div>
                <Badge
                  variant={field.confidence >= 0.75 ? 'confidence-high' : 'confidence-low'}
                >
                  {field.confidence.toFixed(2)}
                </Badge>
              </div>
            ))}
          </div>
          <div className="border-t border-rule px-4 py-2 text-xs text-ink-muted">
            1 low-confidence field awaiting human review — approve once resolved.
          </div>
        </div>
      </div>
    </header>
  );
}
