// docextract-ai/apps/web/app/(marketing)/page.tsx

import { AlertTriangle, Clock, Lock } from 'lucide-react';
import { redirect } from 'next/navigation';

import { DemoCredentials } from '@/components/marketing/demo-credentials';
import { FadeReveal } from '@/components/marketing/fade-reveal';
import { FeatureGrid } from '@/components/marketing/feature-grid';
import { Hero } from '@/components/marketing/hero';
import { SetupSteps } from '@/components/marketing/setup-steps';
import { Badge } from '@/components/ui/badge';
import { getCurrentUser } from '@/lib/auth';

/**
 * Landing page — the front door at "/", owned by the (marketing) group.
 *
 * Replaces the old root redirect (app/page.tsx): a signed-in visitor is
 * still sorted server-side to /dashboard exactly as before, while a
 * signed-out visitor reads the product story instead of bouncing to
 * /login. Every section is a Server Component except the thin
 * IntersectionObserver wrapper (FadeReveal) and clipboard buttons.
 *
 * Sections: Hero → Problem → Solution → Features → Architecture → Two
 * modes → Quick start → Demo credentials → Footer.
 */

const PROBLEMS = [
  {
    icon: Clock,
    title: 'Slow by construction',
    body: 'Someone opens every PDF, reads the fields, and retypes them into a spreadsheet — for every single document.',
  },
  {
    icon: AlertTriangle,
    title: 'Error-prone by hand',
    body: 'Retyped totals, swapped digits, missed line items. The errors surface downstream, where they cost the most.',
  },
  {
    icon: Lock,
    title: 'No record of who did what',
    body: 'A spreadsheet cell has no history. Who entered it, when, and from which document is unanswerable.',
  },
] as const;

const SOLUTION_STEPS = [
  'Extracts fields and tables with a confidence score on every value',
  'Flags low-confidence values for a human instead of guessing',
  'Keeps the source PDF beside every value as evidence',
  'Appends every decision to an append-only audit trail',
] as const;

const TECH_STACK = [
  'Next.js 16',
  'FastAPI',
  'PostgreSQL 16',
  'Supabase',
  'Tailwind v4',
  'TanStack Query',
] as const;

const MODES = [
  {
    name: 'Hosted demo (mock mode)',
    href: 'https://docextract-ai-one.vercel.app',
    cta: 'Open the live demo →',
    points: [
      'No signup, no API keys, nothing to install',
      'Synthetic documents, deterministic extraction',
      'Perfect for recruiters and a two-minute evaluation',
    ],
  },
  {
    name: 'Local Docker (real Vision LLM)',
    href: '/setup',
    cta: 'Follow the setup guide →',
    points: [
      'Real extraction against your own PDFs',
      'Your API key — OpenAI, Groq, or any compatible provider',
      'Your data and credentials stay on your machine',
    ],
  },
] as const;

const MODE_COMPARISON = [
  { dimension: 'Extraction engine', demo: 'MockExtractionProvider (deterministic)', local: 'Vision LLM (OpenAI / Groq / compatible)' },
  { dimension: 'API key required', demo: 'None', local: 'Your own key (free Groq tier works)' },
  { dimension: 'Storage', demo: 'Supabase Storage', local: 'SeaweedFS (S3-compatible)' },
  { dimension: 'Best for', demo: 'Recruiters & quick product walkthroughs', local: 'CTOs, engineers & real-document testing' },
] as const;

export default async function LandingPage() {
  const user = await getCurrentUser();
  if (user !== null) redirect('/dashboard');

  return (
    <main>
      <Hero />

      <section aria-labelledby="problem-heading" className="border-t border-rule px-6 py-16 sm:py-24">
        <div className="mx-auto max-w-6xl">
          <FadeReveal>
            <h2
              id="problem-heading"
              className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl"
            >
              The problem: documents arrive as PDFs, not as data
            </h2>
            <div className="mt-8 grid gap-px border border-rule bg-rule sm:grid-cols-3">
              {PROBLEMS.map((problem) => (
                <article key={problem.title} className="bg-paper p-6">
                  <problem.icon aria-hidden="true" className="size-5 text-accent" />
                  <h3 className="mt-4 text-base font-semibold text-ink">{problem.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-ink-muted">{problem.body}</p>
                </article>
              ))}
            </div>
          </FadeReveal>
        </div>
      </section>

      <section aria-labelledby="solution-heading" className="border-t border-rule px-6 py-16 sm:py-24">
        <div className="mx-auto max-w-6xl">
          <FadeReveal>
            <h2
              id="solution-heading"
              className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl"
            >
              The pipeline automates the first pass — a human makes the call
            </h2>
            <div className="mt-8 flex flex-wrap items-center gap-2 font-mono text-xs">
              {['Upload', 'Extract', 'Review', 'Export'].map((step, index) => (
                <span key={step} className="flex items-center gap-2">
                  {index > 0 ? (
                    <span aria-hidden="true" className="text-ink-muted">
                      →
                    </span>
                  ) : null}
                  <span className="border border-rule bg-paper-muted px-3 py-1.5 text-ink">
                    {step}
                  </span>
                </span>
              ))}
            </div>
            <ol className="mt-8 max-w-3xl space-y-3">
              {SOLUTION_STEPS.map((step, index) => (
                <li key={step} className="flex gap-3 text-sm leading-relaxed text-ink-muted">
                  <span className="font-mono text-accent">{index + 1}.</span>
                  {step}
                </li>
              ))}
            </ol>
          </FadeReveal>
        </div>
      </section>

      <FadeReveal>
        <FeatureGrid />
      </FadeReveal>

      <section aria-labelledby="architecture-heading" className="border-t border-rule px-6 py-16 sm:py-24">
        <div className="mx-auto max-w-6xl">
          <FadeReveal>
            <h2
              id="architecture-heading"
              className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl"
            >
              How it works under the hood
            </h2>
            <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-muted">
              A PostgreSQL-backed job queue (FOR UPDATE SKIP LOCKED), capability-based RBAC,
              and an extraction provider seam that switches from mock to Vision LLM with one
              environment variable.
            </p>

            <div
              role="img"
              aria-label="System context diagram: Web app sends uploads to DocExtract AI API, which stores PDFs in Object Storage, queues jobs in PostgreSQL 16, runs the Extraction Worker with Mock or Vision LLM, and verifies identity with Supabase Auth."
              className="mt-8 border border-rule bg-paper-muted p-6"
            >
              <div className="grid items-center gap-4 md:grid-cols-[1fr_auto_1fr_auto_1fr]">
                <div className="border border-rule bg-paper p-4">
                  <p className="font-mono text-[11px] uppercase tracking-wider text-ink-muted">
                    Client
                  </p>
                  <p className="mt-1 text-sm font-semibold text-ink">Reviewer &amp; Admin UI</p>
                  <p className="mt-1 text-xs text-ink-muted">Next.js 16 · Supabase Auth JWT</p>
                </div>

                <span aria-hidden="true" className="hidden font-mono text-xs text-ink-muted md:block">
                  →
                </span>

                <div className="border border-ink bg-ink p-4 text-paper">
                  <p className="font-mono text-[11px] uppercase tracking-wider text-paper/70">
                    Core platform
                  </p>
                  <p className="mt-1 text-sm font-semibold">FastAPI + Async Worker</p>
                  <p className="mt-1 text-xs text-paper/80">RBAC · PDF validation · Review API</p>
                </div>

                <span aria-hidden="true" className="hidden font-mono text-xs text-ink-muted md:block">
                  →
                </span>

                <div className="space-y-2">
                  <div className="border border-rule bg-paper px-3 py-2">
                    <p className="font-mono text-xs font-medium text-ink">PostgreSQL 16</p>
                    <p className="text-[11px] text-ink-muted">Data · job queue · audit trail</p>
                  </div>
                  <div className="border border-rule bg-paper px-3 py-2">
                    <p className="font-mono text-xs font-medium text-ink">Object Storage</p>
                    <p className="text-[11px] text-ink-muted">Supabase Storage / SeaweedFS</p>
                  </div>
                  <div className="border border-rule bg-paper px-3 py-2">
                    <p className="font-mono text-xs font-medium text-ink">Vision LLM</p>
                    <p className="text-[11px] text-ink-muted">Local Docker Mode only</p>
                  </div>
                </div>
              </div>
            </div>

            <div className="mt-6 flex flex-wrap items-center justify-between gap-4">
              <ul aria-label="Technology stack" className="flex flex-wrap gap-2">
                {TECH_STACK.map((tech) => (
                  <li key={tech}>
                    <Badge variant="default">{tech}</Badge>
                  </li>
                ))}
              </ul>
              <a
                href="https://github.com/Aqu1bK/docextract-ai/blob/main/docs/architecture.md"
                className="text-sm font-medium text-accent underline-offset-4 hover:underline"
              >
                Read the full arc42 architecture docs →
              </a>
            </div>
          </FadeReveal>
        </div>
      </section>

      <section aria-labelledby="modes-heading" className="border-t border-rule px-6 py-16 sm:py-24">
        <div className="mx-auto max-w-6xl">
          <FadeReveal>
            <h2
              id="modes-heading"
              className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl"
            >
              Choose your mode
            </h2>
            <div className="mt-8 grid gap-px border border-rule bg-rule lg:grid-cols-2">
              {MODES.map((mode) => (
                <article key={mode.name} className="bg-paper p-6">
                  <h3 className="text-base font-semibold text-ink">{mode.name}</h3>
                  <ul className="mt-4 space-y-2">
                    {mode.points.map((point) => (
                      <li key={point} className="flex gap-2 text-sm text-ink-muted">
                        <span aria-hidden="true" className="text-accent">
                          —
                        </span>
                        {point}
                      </li>
                    ))}
                  </ul>
                  <a
                    href={mode.href}
                    className="mt-5 inline-block text-sm font-medium text-accent underline-offset-4 hover:underline"
                  >
                    {mode.cta}
                  </a>
                </article>
              ))}
            </div>

            <div className="mt-6 overflow-x-auto border border-rule">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-rule bg-paper-muted">
                    <th scope="col" className="px-4 py-2.5 font-medium text-ink">
                      Dimension
                    </th>
                    <th scope="col" className="px-4 py-2.5 font-medium text-ink">
                      Hosted Demo
                    </th>
                    <th scope="col" className="px-4 py-2.5 font-medium text-ink">
                      Local Docker Mode
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule bg-paper">
                  {MODE_COMPARISON.map((row) => (
                    <tr key={row.dimension}>
                      <th scope="row" className="px-4 py-2.5 font-medium text-ink">
                        {row.dimension}
                      </th>
                      <td className="px-4 py-2.5 text-ink-muted">{row.demo}</td>
                      <td className="px-4 py-2.5 text-ink-muted">{row.local}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </FadeReveal>
        </div>
      </section>

      <FadeReveal>
        <SetupSteps />
      </FadeReveal>

      <DemoCredentials />

      <section aria-label="Sign in" className="border-t border-rule px-6 py-10">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
          <p className="text-sm text-ink-muted">
            Already have an account on this instance?
          </p>
          <a
            href="/login"
            className="text-sm font-medium text-accent underline-offset-4 hover:underline"
          >
            Sign in to workspace →
          </a>
        </div>
      </section>

      <footer className="border-t border-rule px-6 py-10">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-sm font-semibold text-ink">DocExtract AI</p>
            <p className="mt-1 text-xs text-ink-muted">
              Built with modern tools. Designed for production.
            </p>
          </div>
          <nav aria-label="Footer">
            <ul className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-ink-muted">
              <li>
                <a
                  href="https://github.com/Aqu1bK/docextract-ai"
                  className="hover:text-ink hover:underline"
                >
                  GitHub
                </a>
              </li>
              <li>
                <a
                  href="https://docextract-ai-one.vercel.app"
                  className="hover:text-ink hover:underline"
                >
                  Live demo
                </a>
              </li>
              <li>
                <a href="/setup" className="hover:text-ink hover:underline">
                  Setup guide
                </a>
              </li>
              <li>
                <a
                  href="https://github.com/Aqu1bK/docextract-ai/blob/main/docs/architecture.md"
                  className="hover:text-ink hover:underline"
                >
                  Architecture
                </a>
              </li>
            </ul>
          </nav>
          <p className="text-xs text-ink-muted">MIT License · 2026</p>
        </div>
      </footer>
    </main>
  );
}
