// docextract-ai/apps/web/components/review/field-row.tsx

'use client';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import type { FieldRecord } from '@/lib/api';

/**
 * FieldRow — one extracted field with its confidence and review actions.
 *
 * The reviewer's unit of work. The row shows what the machine produced
 * (the mono value, the confidence badge), what the human decided (the
 * status badge), and offers the decisions: Accept (endorse the current
 * value), Correct (replace it, inline), Reject (dismiss it and clear
 * the value), and Revert (a rejected field's undo — restore the machine
 * value, return to pending). The correction form's open state and the
 * mutations live in the parent (FieldList); this row reports intent
 * upward, so the row itself never holds server state.
 *
 * Phase 11.7 derives every button's state from the pair
 * `(field.review_status, documentStatus)` — the two facts that decide
 * whether an action is legal, computed in one pure function
 * (`fieldButtonStates`) instead of scattered `disabled` expressions.
 * The document's verdict closes every control (the backend answers
 * VERDICT_CLOSED 409 regardless; the disabled row is the honest
 * preview of that answer), and the field's own status decides which
 * decisions remain on it.
 *
 * `original_value_text` renders only after a correction or rejection
 * overwrote/cleared the machine value — the row then shows both voices,
 * machine first, human second, in the provenance typography the design
 * system assigns (mono for machine output).
 */
export interface FieldRowProps {
  /** The field to render. */
  field: FieldRecord;
  /** The document's status (drives verdict-closed read-only rendering). */
  documentStatus: string;
  /** Whether this row's correction form is open (parent owns the state). */
  isCorrecting?: boolean;
  /** Disabled while a mutation is in flight (buttons lock). */
  isPending?: boolean;
  /** Instruct parent to accept the field's current value. */
  onAccept: (fieldId: string) => void;
  /** Instruct parent to reject the field (clears its value). */
  onReject: (fieldId: string) => void;
  /** Instruct parent to revert a rejected field to the machine value. */
  onRevert: (fieldId: string) => void;
  /** Instruct parent to open/close this row's correction form. */
  onToggleCorrect: () => void;
}

/** Confidence thresholds mirroring the backend's CONFIDENCE_THRESHOLD=0.75. */
function confidenceVariant(confidence: number): 'confidence-high' | 'confidence-mid' | 'confidence-low' {
  if (confidence >= 0.9) return 'confidence-high';
  if (confidence >= 0.75) return 'confidence-mid';
  return 'confidence-low';
}

/**
 * Review status → Badge variant: one badge variant per FieldReviewStatus
 * enum value, keyed explicitly so the variant union stays compile-time
 * (a template string would widen past it).
 */
const STATUS_VARIANT: Record<string, 'status-pending' | 'status-accepted' | 'status-corrected' | 'status-rejected' | 'status-missing'> = {
  pending: 'status-pending',
  accepted: 'status-accepted',
  corrected: 'status-corrected',
  rejected: 'status-rejected',
  missing: 'status-missing',
};

/**
 * The backend's reviewable pair, mirrored for derivation. When the
 * document is outside these, every control is read-only — the server
 * would answer VERDICT_CLOSED 409 on any of them.
 */
const REVIEWABLE_DOCUMENT_STATUSES = ['needs_review', 'ready_for_review'] as const;

/**
 * One button's derived state: enabled means clickable; read-only means
 * disabled with the verdict-closed affordance (aria-disabled + the muted
 * title that says why).
 */
export interface FieldButtonStates {
  accept: boolean;
  reject: boolean;
  revert: boolean;
  /** The document's verdict is closed — all controls read-only. */
  verdictClosed: boolean;
}

/**
 * Derive the per-field button states from `(field_status, document_status)`.
 *
 * Pure on purpose: the same pair the backend's state machine reads, so
 * the row's controls and the server's 409s agree by construction, and
 * the derivation itself is unit-testable without a rendered component:
 *
 * - pending     → accept/correct/reject on; revert absent (nothing to undo)
 * - accepted    → read-only (an endorsement is closed; correct to reopen)
 * - corrected   → accept on (commits the corrected value); correct/reject on
 * - rejected    → reject read-only; revert on (the undo of the rejection)
 * - verdict closed → everything read-only, revert included
 */
export function fieldButtonStates(
  fieldStatus: string,
  documentStatus: string,
): FieldButtonStates {
  const reviewable = (REVIEWABLE_DOCUMENT_STATUSES as readonly string[]).includes(documentStatus);
  if (!reviewable) {
    return { accept: false, reject: false, revert: false, verdictClosed: true };
  }

  switch (fieldStatus) {
    case 'pending':
      return { accept: true, reject: true, revert: false, verdictClosed: false };
    case 'accepted':
      // Read-only: the endorsement is closed. The backend answers
      // "already accepted or rejected" to a second decision; Correct
      // (below) is the reopen path, so it stays enabled.
      return { accept: false, reject: false, revert: false, verdictClosed: false };
    case 'corrected':
      return { accept: true, reject: true, revert: false, verdictClosed: false };
    case 'rejected':
      return { accept: false, reject: false, revert: true, verdictClosed: false };
    // 'missing' and anything unknown: no decisions offered, nothing to undo.
    default:
      return { accept: false, reject: false, revert: false, verdictClosed: false };
  }
}

/**
 * `display_value` — the backend-computed coalescence of the typed value
 * columns (see `FieldOut.display_value`) — is not yet declared on the
 * shared `FieldRecord` type in `lib/api.ts`. This local view bridges it
 * the same way `LatestJobView` bridged the job alias fields; remove it
 * when `lib/api.ts` declares the field.
 */
type FieldRecordWithDisplayValue = FieldRecord & { display_value?: string | null };

export function FieldRow({
  field,
  documentStatus,
  isCorrecting = false,
  isPending = false,
  onAccept,
  onReject,
  onRevert,
  onToggleCorrect,
}: FieldRowProps) {
  const decided = field.review_status !== 'pending';
  const displayValue =
  (field as FieldRecordWithDisplayValue).display_value ?? field.value_text ?? null;
  const states = fieldButtonStates(field.review_status, documentStatus);

  // The Correct toggle is enabled whenever the document is reviewable
  // (the one control that stays on across every field status); a closed
  // verdict reads it read-only like the rest.
  const correctEnabled = !states.verdictClosed;

  return (
    <div className="border-b border-rule px-3 py-4 last:border-b-0">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-ink">{field.field_label}</span>
            <Badge variant={confidenceVariant(field.confidence)}>
              {field.confidence.toFixed(2)}
            </Badge>
            {decided ? (
              <Badge variant={STATUS_VARIANT[field.review_status] ?? 'status-pending'}>
                {field.review_status}
              </Badge>
            ) : null}
            {field.is_required ? <Badge variant="outline">required</Badge> : null}
            {states.verdictClosed ? <Badge variant="outline">read-only</Badge> : null}
          </div>

          <div className="mt-2 truncate font-mono text-sm text-ink" title={displayValue ?? undefined}>
            {displayValue ?? <span className="text-ink-muted">(no value)</span>}
          </div>

          {field.original_value_text !== null ? (
            <div className="mt-1 truncate font-mono text-xs text-ink-muted" title={field.original_value_text}>
              machine: {field.original_value_text}
            </div>
          ) : null}
        </div>

        <div className="flex shrink-0 gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={isPending || !states.accept}
            aria-disabled={states.verdictClosed || undefined}
            title={states.verdictClosed ? 'The review verdict is closed.' : undefined}
            onClick={() => onAccept(field.id)}
          >
            Accept
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={isPending || !correctEnabled}
            aria-disabled={states.verdictClosed || undefined}
            title={states.verdictClosed ? 'The review verdict is closed.' : undefined}
            onClick={onToggleCorrect}
          >
            {isCorrecting ? 'Cancel' : 'Correct'}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={isPending || !states.reject}
            aria-disabled={states.verdictClosed || undefined}
            title={states.verdictClosed ? 'The review verdict is closed.' : undefined}
            onClick={() => onReject(field.id)}
          >
            Reject
          </Button>
          {states.revert ? (
            <Button
              variant="outline"
              size="sm"
              disabled={isPending}
              onClick={() => onRevert(field.id)}
            >
              Revert
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}