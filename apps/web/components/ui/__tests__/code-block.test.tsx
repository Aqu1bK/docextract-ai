// docextract-ai/apps/web/components/ui/__tests__/code-block.test.tsx

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { CodeBlock } from '@/components/ui/code-block';

/**
 * CodeBlock tests: verifies the snippet renders verbatim, the copy button
 * writes to the clipboard with honest "Copied!" feedback, and a clipboard
 * rejection surfaces "Copy failed" rather than silently pretending it worked.
 */
describe('CodeBlock', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders the snippet and accessible copy control', () => {
    render(<CodeBlock code="docker compose up -d" label="Copy startup command" />);

    expect(screen.getByText('docker compose up -d')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Copy startup command' })).toBeInTheDocument();
  });

  it('copies the snippet and announces Copied! feedback', async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);

    render(<CodeBlock code="make test" label="Copy test command" />);
    await user.click(screen.getByRole('button', { name: 'Copy test command' }));

    expect(writeText).toHaveBeenCalledWith('make test');
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Copy test command' })).toHaveTextContent(
        'Copied!',
      );
    });
  });

  it('surfaces honest failure feedback when clipboard write rejects', async () => {
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));

    render(<CodeBlock code="make lint" label="Copy lint command" />);
    await user.click(screen.getByRole('button', { name: 'Copy lint command' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Copy lint command' })).toHaveTextContent(
        'Copy failed',
      );
    });
  });
});
