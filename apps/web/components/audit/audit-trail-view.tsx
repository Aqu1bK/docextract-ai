'use client';

import { useState } from 'react';

import { AuditTimeline } from '@/components/audit/audit-timeline';
import { Button } from '@/components/ui/button';
import { useOrgAuditLogs } from '@/lib/queries';

/**
 * AuditTrailView — the org-wide audit trail (Phase 9D).
 *
 * The per-document timeline widened to the whole organization: the same
 * rows, the same newest-first order, the same AuditTimeline + AuditEvent
 * rendering (system rows and human rows together — the trail's job is
 * what happened, not just what one caller did). The pager is "Newer /
 * Older" rather than page numbers because a trail reads like a feed:
 * you page backwards through history, 20 rows at a time.
 */

const PAGE_SIZE = 20;

export function AuditTrailView() {
  const [skip, setSkip] = useState(0);
  const { data, isPending, isError, refetch } = useOrgAuditLogs(skip, PAGE_SIZE);

  const hasRows = (data?.length ?? 0) > 0;
  const canGoOlder = hasRows && data !== undefined && data.length === PAGE_SIZE;
  const canGoNewer = skip > 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Audit trail</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Every system and human action in this organization, newest first.
        </p>
      </div>

      {isError ? (
        <div className="border border-rule bg-paper p-8 text-center">
          <p className="text-sm text-ink">Could not load the audit trail.</p>
          <p className="mt-1 text-xs text-ink-muted">
            The backend may be unreachable — is the API running?
          </p>
          <Button
            variant="outline"
            size="sm"
            className="mt-4"
            onClick={() => {
              void refetch();
            }}
          >
            Retry
          </Button>
        </div>
      ) : isPending ? (
        <div className="border border-rule bg-paper p-4" aria-busy="true" aria-label="Loading audit trail">
          {Array.from({ length: 5 }, (_, index) => (
            <div key={index} className="mb-4 h-4 w-2/3 bg-paper-muted last:mb-0" />
          ))}
        </div>
      ) : (
        <div className="space-y-3">
          <AuditTimeline logs={data ?? []} />

          <div className="flex items-center justify-between border border-rule bg-paper px-3 py-2">
            <p className="text-xs text-ink-muted">
              {skip === 0 ? 'Newest 20 events' : `Events ${skip + 1}–${skip + (data?.length ?? 0)}`}
            </p>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={!canGoNewer}
                onClick={() => setSkip(Math.max(0, skip - PAGE_SIZE))}
              >
                Newer
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={!canGoOlder}
                onClick={() => setSkip(skip + PAGE_SIZE)}
              >
                Older
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
