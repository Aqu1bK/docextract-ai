// docextract-ai/apps/web/components/marketing/fade-reveal.tsx

'use client';

import { useEffect, useRef, useState } from 'react';

/**
 * FadeReveal — scroll-triggered entrance for marketing sections.
 *
 * IntersectionObserver (not an animation library): zero bundle cost, and
 * the transition rides the design system's motion contract — the tokens
 * --ease-standard / --duration-state from globals.css, never ad-hoc
 * values. Once revealed it stays revealed (disconnect after the first
 * intersection: an element that re-animates on every scroll reads as
 * jitter, not polish). Reduced-motion callers already get every
 * transition collapsed by the global prefers-reduced-motion block.
 */
export function FadeReveal({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [isVisible, setIsVisible] = useState(false);

  useEffect(() => {
    const node = ref.current;
    if (node === null) return;

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setIsVisible(true);
          observer.disconnect();
        }
      },
      { threshold: 0.15 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      className={`transition-all ${
        isVisible ? 'translate-y-0 opacity-100' : 'translate-y-4 opacity-0'
      }`}
      style={{
        transitionDuration: 'var(--duration-state)',
        transitionTimingFunction: 'var(--ease-standard)',
      }}
    >
      {children}
    </div>
  );
}
