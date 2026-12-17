// docextract-ai/apps/web/components/ui/code-block.tsx

'use client';

import { CopyButton } from '@/components/ui/copy-button';

/**
 * CodeBlock — a copyable command or snippet on the Ink-on-Paper surface.
 *
 * Paper-muted background, hairline border, JetBrains Mono body (machine
 * output per the typography contract), with the copy control always
 * visible: hover-revealed buttons are unreachable on touch screens and
 * invisible to keyboard users, so the affordance never hides.
 */
export function CodeBlock({ code, label }: { code: string; label: string }) {
  return (
    <div className="relative border border-rule bg-paper-muted">
      <pre className="overflow-x-auto p-4 pr-24">
        <code className="font-mono text-sm text-ink">{code}</code>
      </pre>
      <div className="absolute right-2 top-2">
        <CopyButton value={code} label={label} />
      </div>
    </div>
  );
}
