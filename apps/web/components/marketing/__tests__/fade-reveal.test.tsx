// docextract-ai/apps/web/components/marketing/__tests__/fade-reveal.test.tsx

import { act, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { FadeReveal } from '@/components/marketing/fade-reveal';

/**
 * FadeReveal tests: verifies the IntersectionObserver lifecycle — starts
 * unrevealed, reveals and disconnects on first intersection, and cleans
 * up on unmount if never intersected.
 */
describe('FadeReveal', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('starts hidden, reveals on first intersection, and disconnects observer', () => {
    let trigger: IntersectionObserverCallback | null = null;
    const observe = vi.fn();
    const disconnect = vi.fn();

    vi.stubGlobal(
      'IntersectionObserver',
      vi.fn().mockImplementation((callback: IntersectionObserverCallback) => {
        trigger = callback;
        return { observe, disconnect, unobserve: vi.fn() };
      }),
    );

    const { container } = render(
      <FadeReveal>
        <p>Section content</p>
      </FadeReveal>,
    );

    const wrapper = container.firstElementChild as HTMLElement;
    expect(screen.getByText('Section content')).toBeInTheDocument();
    expect(observe).toHaveBeenCalledWith(wrapper);
    expect(wrapper.className).toContain('opacity-0');

    act(() => {
      trigger?.([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver);
    });

    expect(wrapper.className).toContain('opacity-100');
    expect(disconnect).toHaveBeenCalled();
  });

  it('disconnects the observer on unmount', () => {
    const disconnect = vi.fn();
    vi.stubGlobal(
      'IntersectionObserver',
      vi.fn().mockImplementation(() => ({
        observe: vi.fn(),
        disconnect,
        unobserve: vi.fn(),
      })),
    );

    const { unmount } = render(
      <FadeReveal>
        <p>Ephemeral</p>
      </FadeReveal>,
    );
    unmount();

    expect(disconnect).toHaveBeenCalled();
  });
});
