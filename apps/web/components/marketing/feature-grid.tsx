// docextract-ai/apps/web/components/marketing/feature-grid.tsx

import {
  Eye,
  FileDown,
  FlaskConical,
  ScrollText,
  Target,
  Zap,
  type LucideIcon,
} from 'lucide-react';

/**
 * FeatureGrid — the six capabilities, stated as outcomes rather than
 * features. Every claim here maps to a real, shipped surface (see
 * docs/product-contract.md); the icons come from lucide-react, which the
 * app already carries, so the grid adds no dependency weight.
 */

interface Feature {
  icon: LucideIcon;
  title: string;
  description: string;
}

const FEATURES: Feature[] = [
  {
    icon: Target,
    title: 'Confidence scoring',
    description:
      'Every extracted field carries a score. Reviewers spend their time on the 0.64 totals, not the 0.98 invoice numbers.',
  },
  {
    icon: Eye,
    title: 'Vision LLM extraction',
    description:
      'OpenAI, Groq, or any OpenAI-compatible provider reads scanned pages. Switching providers is one environment variable.',
  },
  {
    icon: ScrollText,
    title: 'Complete audit trail',
    description:
      'Who uploaded, who corrected, who approved, and when — appended, never edited, queryable per document and per user.',
  },
  {
    icon: FileDown,
    title: 'Export when approved',
    description:
      'Reviewed data leaves as JSON or CSV, mode-labeled so mock output can never masquerade as production data.',
  },
  {
    icon: FlaskConical,
    title: 'Mock mode',
    description:
      'Deterministic, pre-defined results with zero API cost — the hosted demo runs it, and CI tests against it.',
  },
  {
    icon: Zap,
    title: 'Docker-first setup',
    description:
      'One compose file brings up PostgreSQL, S3 storage, the API, the worker, and the web app on your machine.',
  },
];

export function FeatureGrid() {
  return (
    <section aria-labelledby="features-heading" className="px-6 py-16">
      <div className="mx-auto max-w-6xl">
        <h2
          id="features-heading"
          className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl"
        >
          What the pipeline does for you
        </h2>
        <div className="mt-8 grid gap-px border border-rule bg-rule sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((feature) => (
            <article
              key={feature.title}
              className="bg-paper p-6 transition-colors hover:bg-paper-muted"
            >
              <feature.icon aria-hidden="true" className="size-6 text-accent" />
              <h3 className="mt-4 text-base font-semibold text-ink">{feature.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-ink-muted">
                {feature.description}
              </p>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
