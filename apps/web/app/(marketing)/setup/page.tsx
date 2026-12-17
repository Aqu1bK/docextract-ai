// docextract-ai/apps/web/app/(marketing)/setup/page.tsx

import type { Metadata } from 'next';
import Link from 'next/link';

import { CodeBlock } from '@/components/ui/code-block';

/**
 * Setup page — the Local Docker Mode walkthrough, mirror of
 * docs/LOCAL_SETUP.md (same steps, same verified commands).
 *
 * Every command on this page was executed against the real stack, and
 * every response shown is what the services actually return (e.g. the
 * readiness probe answers {"status":"ok","checks":{"database":"ok"}} —
 * there is no storage check). Where the flow has a real gotcha (auth is
 * Supabase-side, the API has no login route), the page says so instead
 * of documenting an endpoint that would 404.
 *
 * Layout: sticky table of contents on wide screens (the anchor list is
 * the section map; ids match the LOCAL_SETUP.md anchors), single column
 * content capped for readability.
 */

export const metadata: Metadata = {
  title: 'Local setup guide',
  description: 'Run DocExtract AI locally with Docker and a real Vision LLM.',
};

const TOC = [
  { id: 'prerequisites', label: 'Prerequisites' },
  { id: 'clone-and-configure', label: 'Clone and configure' },
  { id: 'supabase-setup', label: 'Supabase setup' },
  { id: 'auth-users', label: 'Create auth users' },
  { id: 'start-the-stack', label: 'Start the stack' },
  { id: 'seed-demo-data', label: 'Seed demo data' },
  { id: 'verify-setup', label: 'Verify setup' },
  { id: 'troubleshooting', label: 'Troubleshooting' },
  { id: 'development-workflow', label: 'Development workflow' },
] as const;

function StepHeading({ id, index, title }: { id: string; index: number; title: string }) {
  return (
    <h2 id={id} className="scroll-mt-8 text-xl font-semibold tracking-tight text-ink">
      <span className="mr-2 font-mono text-accent">{String(index).padStart(2, '0')}</span>
      {title}
    </h2>
  );
}

function Callout({ tone, title, children }: { tone: 'warning' | 'note'; title: string; children: React.ReactNode }) {
  return (
    <div
      className={`border-l-4 p-4 ${
        tone === 'warning' ? 'border-confidence-low bg-confidence-low/5' : 'border-accent bg-accent/5'
      }`}
    >
      <p className="text-sm font-semibold text-ink">{title}</p>
      <div className="mt-1 text-sm leading-relaxed text-ink-muted">{children}</div>
    </div>
  );
}

const QUICK_REFERENCE = [
  { label: 'Web app', value: 'http://localhost:3000' },
  { label: 'API + Swagger', value: 'http://localhost:8000/docs' },
  { label: 'Readiness', value: 'GET /api/v1/healthz/ready' },
  { label: 'PostgreSQL', value: 'localhost:5432 (docextract)' },
  { label: 'SeaweedFS S3', value: 'http://localhost:9000' },
] as const;

export default function SetupPage() {
  return (
    <main className="mx-auto max-w-7xl px-6 py-10">
      <p className="mb-2">
        <Link href="/" className="text-sm text-accent underline-offset-4 hover:underline">
          ← Back to overview
        </Link>
      </p>
      <h1 className="text-3xl font-semibold tracking-tight text-ink">
        Local Docker setup guide
      </h1>
      <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-muted">
        Run the full stack on your machine with real Vision LLM extraction. Markdown version:{' '}
        <a
          href="https://github.com/Aqu1bK/docextract-ai/blob/main/docs/LOCAL_SETUP.md"
          className="text-accent underline-offset-4 hover:underline"
        >
          docs/LOCAL_SETUP.md
        </a>
        .
      </p>

      <div className="mt-10 flex flex-col gap-10 lg:flex-row">
        <nav aria-label="Table of contents" className="lg:w-56 lg:shrink-0">
          <ol className="space-y-1 border-l border-rule pl-4 text-sm lg:sticky lg:top-8">
            {TOC.map((entry, index) => (
              <li key={entry.id}>
                <a
                  href={`#${entry.id}`}
                  className="flex gap-2 text-ink-muted hover:text-ink hover:underline"
                >
                  <span className="font-mono text-xs">{String(index + 1).padStart(2, '0')}</span>
                  {entry.label}
                </a>
              </li>
            ))}
          </ol>
        </nav>

        <div className="min-w-0 max-w-3xl space-y-12">
          <section>
            <StepHeading id="prerequisites" index={1} title="Prerequisites" />
            <ul className="mt-4 space-y-2 text-sm leading-relaxed text-ink-muted">
              <li>
                Docker Desktop 24.0+ with Compose v2 (<code className="font-mono text-xs">docker compose version</code>)
              </li>
              <li>Git 2.40+</li>
              <li>Python 3.12+ (for the auth-user script)</li>
              <li>A free Supabase account — auth is hosted there even for local development</li>
              <li>10 GB+ free disk for images and volumes</li>
              <li>Optional: an OpenAI or Groq API key for vision mode (mock mode needs none)</li>
            </ul>
          </section>

          <section>
            <StepHeading id="clone-and-configure" index={2} title="Clone and configure" />
            <div className="mt-4 space-y-3">
              <CodeBlock
                code="git clone https://github.com/Aqu1bK/docextract-ai.git && cd docextract-ai"
                label="Copy the clone command"
              />
              <CodeBlock
                code="cp .env.example docker/.env"
                label="Copy the env template command"
              />
              <p className="text-sm leading-relaxed text-ink-muted">
                Fill the Supabase values into <code className="font-mono text-xs">docker/.env</code>{' '}
                (next step). Leave <code className="font-mono text-xs">EXTRACTION_MODE=mock</code>{' '}
                until you deliberately want paid AI calls.
              </p>
            </div>
          </section>

          <section>
            <StepHeading id="supabase-setup" index={3} title="Supabase setup" />
            <ol className="mt-4 list-decimal space-y-2 pl-5 text-sm leading-relaxed text-ink-muted">
              <li>
                Create a free project at{' '}
                <a
                  href="https://supabase.com/dashboard"
                  target="_blank"
                  rel="noreferrer"
                  className="text-accent underline-offset-4 hover:underline"
                >
                  supabase.com/dashboard
                </a>
                .
              </li>
              <li>
                Project Settings → API: copy the Project URL (
                <code className="font-mono text-xs">SUPABASE_URL</code>), the anon key, and the
                service_role key.
              </li>
              <li>
                Project Settings → API → JWT Settings: copy{' '}
                <code className="font-mono text-xs">SUPABASE_JWT_SECRET</code> — the API validates
                every request against it.
              </li>
            </ol>
            <div className="mt-4">
              <Callout tone="warning" title="The service_role key bypasses row-level security">
                It stays in <code className="font-mono text-xs">docker/.env</code> (gitignored) and
                in the Supabase dashboard. Never commit it, never ship it to the browser bundle.
              </Callout>
            </div>
          </section>

          <section>
            <StepHeading id="auth-users" index={4} title="Create the demo auth users" />
            <p className="mt-4 text-sm leading-relaxed text-ink-muted">
              The database seed creates the workspace rows; the Supabase Auth accounts come from
              this script (idempotent — safe to re-run):
            </p>
            <div className="mt-3 space-y-3">
              <CodeBlock
                code={'export SUPABASE_URL="https://your-project.supabase.co"\nexport SUPABASE_SERVICE_ROLE_KEY="eyJ..."'}
                label="Copy the Supabase credential exports"
              />
              <CodeBlock
                code="python scripts/create_auth_users.py"
                label="Copy the auth user creation command"
              />
            </div>
            <p className="mt-3 text-sm leading-relaxed text-ink-muted">
              Demo logins: <code className="font-mono text-xs">admin@demo.docextract.ai /
              DemoAdmin123!</code> and the reviewer / uploader / viewer twins.
            </p>
          </section>

          <section>
            <StepHeading id="start-the-stack" index={5} title="Start the stack" />
            <div className="mt-4 space-y-3">
              <CodeBlock
                code="docker compose -f docker/docker-compose.yml up --build -d"
                label="Copy the compose startup command"
              />
              <CodeBlock
                code="docker compose -f docker/docker-compose.yml logs -f"
                label="Copy the log tailing command"
              />
            </div>
            <p className="mt-3 text-sm leading-relaxed text-ink-muted">
              What happens: PostgreSQL goes healthy → SeaweedFS starts and{' '}
              <code className="font-mono text-xs">s3-init</code> creates the documents bucket → the
              API runs Alembic migrations then boots → the worker polls the queue → Next.js
              builds and serves. First build takes a few minutes; later starts are seconds.
            </p>
            <div className="mt-4">
              <Callout tone="note" title="Local Postgres already on port 5432?">
                Stop it first, or map the compose db to another host port with a compose override
                (<code className="font-mono text-xs">{'ports: ["5433:5432"]'}</code>) — the stack
                talks to the db over the internal network either way.
              </Callout>
            </div>
          </section>

          <section>
            <StepHeading id="seed-demo-data" index={6} title="Seed demo data" />
            <div className="mt-4">
              <CodeBlock
                code="docker compose -f docker/docker-compose.yml exec api python -m app.db.seed --demo"
                label="Copy the seed command"
              />
            </div>
            <p className="mt-3 text-sm leading-relaxed text-ink-muted">
              Idempotent get-or-create: re-running never duplicates.
            </p>
          </section>

          <section>
            <StepHeading id="verify-setup" index={7} title="Verify setup" />
            <div className="mt-4 space-y-3">
              <CodeBlock
                code="curl http://localhost:8000/api/v1/healthz/ready"
                label="Copy the readiness check command"
              />
              <pre className="overflow-x-auto border border-rule bg-paper-muted p-4">
                <code className="font-mono text-xs text-ink">
                  {'{"status":"ok","checks":{"database":"ok"}}'}
                </code>
              </pre>
              <ol className="list-decimal space-y-2 pl-5 text-sm leading-relaxed text-ink-muted">
                <li>
                  Open <code className="font-mono text-xs">http://localhost:3000</code> — the
                  landing page loads.
                </li>
                <li>
                  Sign in with <code className="font-mono text-xs">admin@demo.docextract.ai</code>{' '}
                  and upload a PDF: it moves uploaded → queued → processing → needs_review.
                </li>
                <li>
                  Review the extracted fields, approve, and export as JSON or CSV.
                </li>
              </ol>
            </div>
          </section>

          <section>
            <StepHeading id="troubleshooting" index={8} title="Troubleshooting" />
            <div className="mt-4 space-y-6 text-sm leading-relaxed text-ink-muted">
              <div>
                <h3 className="font-semibold text-ink">401 on every request after login</h3>
                <p className="mt-1">
                  Auth is Supabase-side — the API has no login route. Check{' '}
                  <code className="font-mono text-xs">SUPABASE_JWT_SECRET</code> in{' '}
                  <code className="font-mono text-xs">docker/.env</code> against Project Settings →
                  API → JWT Settings, then recreate the container:{' '}
                  <code className="font-mono text-xs">docker compose -f docker/docker-compose.yml up -d --force-recreate api worker</code>.
                </p>
              </div>
              <div>
                <h3 className="font-semibold text-ink">Port already in use (3000 / 5432 / 9000)</h3>
                <p className="mt-1">
                  Stop the local service, or change the host side of the port mapping in a compose
                  override file (e.g. <code className="font-mono text-xs">{'"3001:3000"'}</code>).
                </p>
              </div>
              <div>
                <h3 className="font-semibold text-ink">Storage errors on upload</h3>
                <p className="mt-1">
                  <code className="font-mono text-xs">docker compose -f docker/docker-compose.yml logs s3-init</code>{' '}
                  — the bucket creation must have completed before the API started. Re-run{' '}
                  <code className="font-mono text-xs">up -d</code> after a failed init.
                </p>
              </div>
              <div>
                <h3 className="font-semibold text-ink">Vision extraction returns empty fields</h3>
                <p className="mt-1">
                  Verify the key against your provider{'’'}s models endpoint, confirm{' '}
                  <code className="font-mono text-xs">OPENAI_BASE_URL</code> matches the provider,
                  and pick a vision-capable model in{' '}
                  <code className="font-mono text-xs">OPENAI_VISION_MODEL</code>. The worker log
                  shows the provider error:{' '}
                  <code className="font-mono text-xs">
                    docker compose -f docker/docker-compose.yml logs worker
                  </code>
                  .
                </p>
              </div>
              <div>
                <h3 className="font-semibold text-ink">Migration failure on API boot</h3>
                <p className="mt-1">
                  <code className="font-mono text-xs">docker compose -f docker/docker-compose.yml down -v</code>{' '}
                  resets volumes (deletes data), then start again and re-seed.
                </p>
              </div>
            </div>
          </section>

          <section>
            <StepHeading id="development-workflow" index={9} title="Development workflow" />
            <div className="mt-4 space-y-3 text-sm leading-relaxed text-ink-muted">
              <p>
                Containers run production builds — they do not auto-reload. Edit on the host with{' '}
                <code className="font-mono text-xs">make dev-api</code> /{' '}
                <code className="font-mono text-xs">make dev-web</code>; use the Docker stack for
                demos and end-to-end checks.
              </p>
              <CodeBlock
                code="make test          # pytest + vitest\nmake lint          # ruff + eslint\nmake typecheck     # mypy + tsc\nmake reset-demo    # wipe demo data, re-seed"
                label="Copy the development workflow commands"
              />
              <p>
                Database shell:{' '}
                <code className="font-mono text-xs">
                  docker compose -f docker/docker-compose.yml exec db psql -U docextract -d docextract
                </code>
                . Stop everything with{' '}
                <code className="font-mono text-xs">make docker-down</code>; delete volumes (and
                all local data) with <code className="font-mono text-xs">make docker-clean</code>.
              </p>
              <p>
                External references:{' '}
                <a
                  href="https://docs.docker.com/compose/"
                  target="_blank"
                  rel="noreferrer"
                  className="text-accent underline-offset-4 hover:underline"
                >
                  Docker Compose docs
                </a>
                {' · '}
                <a
                  href="https://supabase.com/docs/guides/auth"
                  target="_blank"
                  rel="noreferrer"
                  className="text-accent underline-offset-4 hover:underline"
                >
                  Supabase Auth guide
                </a>
                {' · '}
                <a
                  href="https://alembic.sqlalchemy.org/en/latest/tutorial.html"
                  target="_blank"
                  rel="noreferrer"
                  className="text-accent underline-offset-4 hover:underline"
                >
                  Alembic tutorial
                </a>
                .
              </p>
            </div>
          </section>
        </div>

        <aside aria-label="Quick reference" className="hidden w-64 shrink-0 xl:block">
          <div className="sticky top-8 space-y-6">
            <div className="border border-rule bg-paper-muted p-4">
              <p className="font-mono text-[11px] uppercase tracking-wider text-ink-muted">
                Local endpoints
              </p>
              <dl className="mt-3 space-y-3 text-xs">
                {QUICK_REFERENCE.map((item) => (
                  <div key={item.label}>
                    <dt className="text-ink-muted">{item.label}</dt>
                    <dd className="mt-0.5 font-mono text-ink">{item.value}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <div className="border border-rule bg-paper-muted p-4">
              <p className="font-mono text-[11px] uppercase tracking-wider text-ink-muted">
                Extraction modes
              </p>
              <dl className="mt-3 space-y-2 text-xs">
                <div>
                  <dt className="font-mono text-ink">mock</dt>
                  <dd className="text-ink-muted">Deterministic, no key</dd>
                </div>
                <div>
                  <dt className="font-mono text-ink">vision</dt>
                  <dd className="text-ink-muted">Real Vision LLM</dd>
                </div>
                <div>
                  <dt className="font-mono text-ink">light_parser</dt>
                  <dd className="text-ink-muted">Native PDF text only</dd>
                </div>
              </dl>
            </div>
          </div>
        </aside>
      </div>
    </main>
  );
}
