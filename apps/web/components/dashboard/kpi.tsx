// docextract-ai/apps/web/components/dashboard/kpi.tsx

'use client';

import Link from 'next/link';

/**
 * The KPI band's two tiles (Phase 11.5).
 *
 * Both tiles are the same shape on purpose — hairline border, mono
 * numeral (machine facts are set in JetBrains Mono per the design
 * system's typography contract), muted label — so a band of them reads
 * as one instrument row. The hero inverts to ink-on-ink: the single
 * number this role's job turns on gets the strongest surface the paper
 * palette has, and the secondary tiles stay recessed around it.
 *
 * A null value renders as "—": pending data and failed data both show
 * an honest placeholder rather than a guessed zero.
 */

/** 1536 → "1.5 KB"; the one byte formatter every tile shares. */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes;
  let unit = -1;
  do {
    value /= 1024;
    unit += 1;
  } while (value >= 1024 && unit < units.length - 1);
  return `${value >= 100 ? Math.round(value) : value.toFixed(1)} ${units[unit]}`;
}

interface KpiTileProps {
  label: string;
  value: number | null;
  href?: string;
  format?: 'number' | 'bytes';
}

function displayValue({ value, format }: KpiTileProps): string {
  if (value === null) return '—';
  return format === 'bytes' ? formatBytes(value) : String(value);
}

/** The band's lead tile: inverted ink surface, the job's headline number. */
export function HeroKPI(props: KpiTileProps) {
  const body = (
    <>
      <span className="font-mono text-3xl text-paper">{displayValue(props)}</span>
      <span className="mt-1 block text-xs text-paper/70">{props.label}</span>
    </>
  );
  if (props.href !== undefined) {
    return (
      <Link
        href={props.href}
        className="animate-fade-rise block border border-ink bg-ink px-4 py-3 transition-colors hover:bg-accent-hover"
      >
        {body}
      </Link>
    );
  }
  return (
    <div className="animate-fade-rise border border-ink bg-ink px-4 py-3">{body}</div>
  );
}

/** A secondary tile: recessed paper surface around the hero. */
export function SecondaryKPI(props: KpiTileProps) {
  const body = (
    <>
      <span className="font-mono text-3xl text-ink">{displayValue(props)}</span>
      <span className="mt-1 block text-xs text-ink-muted">{props.label}</span>
    </>
  );
  if (props.href !== undefined) {
    return (
      <Link
        href={props.href}
        className="animate-fade-rise block border border-rule bg-paper px-4 py-3 transition-colors hover:bg-paper-muted"
      >
        {body}
      </Link>
    );
  }
  return <div className="animate-fade-rise border border-rule bg-paper px-4 py-3">{body}</div>;
}

/** The band's loading shape — real tiles, muted fills, no layout jump. */
export function KpiSkeleton({ count = 4 }: { count?: number }) {
  return (
    <>
      {Array.from({ length: count }, (_, index) => (
        <div
          key={index}
          className="border border-rule bg-paper px-4 py-3"
          aria-hidden
        >
          <div className="h-8 w-10 bg-paper-muted" />
          <div className="mt-2 h-3 w-20 bg-paper-muted" />
        </div>
      ))}
    </>
  );
}
