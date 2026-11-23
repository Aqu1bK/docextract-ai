import { useExportDownloadUrl } from '@/lib/queries';
import type { ExportRecord } from '@/lib/api';
import { Badge } from '@/components/ui/badge';

/**
 * ExportRow — one past export with its download link.
 *
 * Shows the format, status (with badge), row count, created timestamp,
 * and the retention expiry (after which the bytes are deleted). For
 * COMPLETED exports, the download action uses the same blob-URL
 * pattern as the sidebar Exports page — the Bearer token rides on the
 * fetch (impossible for a plain `<a href>`), and the object URL is
 * same-origin, cacheable, and — with the `download` attribute — a
 * save dialog.
 *
 * PENDING exports render as "Download unavailable" because the bytes
 * haven't been generated yet.
 */

interface ExportRowProps {
  documentId: string;
  exportRecord: ExportRecord;
}

const STATUS_VARIANT: Record<string, 'status-accepted' | 'status-pending' | 'status-rejected'> = {
  completed: 'status-accepted',
  pending: 'status-pending',
  failed: 'status-rejected',
};

/**
 * Format an ISO timestamp to a human-readable string using Intl.DateTimeFormat.
 * Uses the user's locale and timezone automatically.
 */
function formatTimestamp(isoString: string): string {
  const date = new Date(isoString);
  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}

export function ExportRow({ documentId, exportRecord }: ExportRowProps) {
  const isCompleted = exportRecord.status === 'completed';
  const { data: blobUrl } = useExportDownloadUrl(documentId, exportRecord.id);

  return (
    <div className="flex items-center justify-between border-b border-rule py-3 last:border-b-0">
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-mono text-sm uppercase">{exportRecord.format}</span>
          <Badge variant={STATUS_VARIANT[exportRecord.status] ?? 'status-pending'}>
            {exportRecord.status}
          </Badge>
        </div>
        <div className="flex items-center gap-3 text-xs text-ink-muted">
          {exportRecord.row_count !== null && <span>{exportRecord.row_count} rows</span>}
          <span>Created {formatTimestamp(exportRecord.created_at)}</span>
          {exportRecord.expires_at && <span>Expires {formatTimestamp(exportRecord.expires_at)}</span>}
        </div>
        {exportRecord.status === 'failed' && exportRecord.error_message && (
          <p className="text-xs text-error">{exportRecord.error_message}</p>
        )}
      </div>
      <div>
        {isCompleted && blobUrl ? (
          <a href={blobUrl} download className="text-sm font-medium underline">
            Download
          </a>
        ) : (
          <span className="text-sm text-ink-muted">
            {exportRecord.status === 'pending' ? 'Preparing…' : 'Unavailable'}
          </span>
        )}
      </div>
    </div>
  );
}