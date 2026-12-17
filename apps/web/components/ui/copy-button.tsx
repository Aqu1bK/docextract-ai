// docextract-ai/apps/web/components/ui/copy-button.tsx

'use client';

import { useState } from 'react';

/**
 * CopyButton — one small "copy to clipboard" control with honest feedback.
 *
 * The single copy primitive for the marketing pages (code blocks, demo
 * credentials): Clipboard API when available, "Copied!" for two seconds,
 * and an explicit failure state instead of a silent swallow — a copy
 * button that pretends to succeed teaches the user not to trust it.
 */
export function CopyButton({ value, label }: { value: string; label: string }) {
  const [feedback, setFeedback] = useState<'idle' | 'copied' | 'failed'>('idle');

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback('copied');
    } catch {
      // Clipboard writes fail on non-secure origins (http on a LAN IP, for
      // example). Surface it; the user can still select the text manually.
      setFeedback('failed');
    }
    setTimeout(() => setFeedback('idle'), 2000);
  }

  return (
    <button
      type="button"
      onClick={handleCopy}
      aria-label={label}
      className="border border-rule bg-paper px-2 py-1 font-mono text-xs text-ink-muted transition-colors hover:border-accent hover:text-ink"
    >
      {feedback === 'copied' ? 'Copied!' : feedback === 'failed' ? 'Copy failed' : 'Copy'}
    </button>
  );
}
