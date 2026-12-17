// docextract-ai/apps/web/components/marketing/setup-steps.tsx

import { Button } from '@/components/ui/button';
import { CodeBlock } from '@/components/ui/code-block';

/**
 * SetupSteps — the landing page's quick start: the three commands that
 * go from clone to a running stack, with the honest caveat that Supabase
 * credentials come between step 2 and 3 (the full story lives at /setup,
 * which is where the secondary link points).
 */
export function SetupSteps() {
  return (
    <section aria-labelledby="quickstart-heading" className="border-t border-rule px-6 py-16">
      <div className="mx-auto max-w-4xl">
        <h2
          id="quickstart-heading"
          className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl"
        >
          Get started in three steps
        </h2>
        <ol className="mt-8 space-y-8">
          <li>
            <p className="mb-3 text-sm font-medium text-ink">
              <span className="mr-2 font-mono text-accent">1.</span>
              Clone the repository
            </p>
            <CodeBlock
              code="git clone https://github.com/Aqu1bK/docextract-ai.git && cd docextract-ai"
              label="Copy the git clone command"
            />
          </li>
          <li>
            <p className="mb-3 text-sm font-medium text-ink">
              <span className="mr-2 font-mono text-accent">2.</span>
              Create a free Supabase project and fill in its credentials
            </p>
            <CodeBlock
              code="cp .env.example docker/.env  # then add your SUPABASE_URL, keys, and JWT secret"
              label="Copy the environment setup command"
            />
          </li>
          <li>
            <p className="mb-3 text-sm font-medium text-ink">
              <span className="mr-2 font-mono text-accent">3.</span>
              Start the full stack and seed the demo data
            </p>
            <CodeBlock
              code="docker compose -f docker/docker-compose.yml up --build -d && docker compose -f docker/docker-compose.yml exec api python -m app.db.seed --demo"
              label="Copy the Docker Compose startup command"
            />
          </li>
        </ol>
        <div className="mt-8">
          <Button asChild variant="outline">
            <a href="/setup">Full setup guide — auth users, vision mode, troubleshooting →</a>
          </Button>
        </div>
      </div>
    </section>
  );
}
