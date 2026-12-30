'use client';

import { useState } from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ApiError } from '@/lib/api';
import type { FieldRecord } from '@/lib/api';
import { useApproveDocument, useRejectDocument } from '@/lib/queries';

/**
 * DocumentActions — the document-level verdict: approve or reject.
 *
 * Approval is earned, not clicked: the backend's APPROVAL_BLOCKED 409
 * carries a machine-readable `blockers` list, and this panel mirrors
 * the SAME THREE conditions the backend checks (required fields
 * unresolved; a required ROLE no field carries; low-confidence fields
 * still pending) from the live field data, so the reviewer sees what
 * stands between them and approval BEFORE the button fails. When the
 * server refuses anyway, the refusal's `details.blockers` replace the
 * local mirror and render with human-readable reasons — the server is
 * the enforcement truth; this panel is display only.
 *
 * The mirror's role table is the TS twin of
 * `app/domain/field_schema.py` (ADR-007: required roles follow the
 * product contract — identifier / date / total for invoices; vendor is
 * optional). Keep the two tables in sync; the parity tests on both
 * sides of the wire pin the agreement (see
 * `TestEligibilityParity` server-side and `computeBlockers` parity
 * client-side).
 *
 * Rejection is always available for a reviewable document and takes
 * an optional reason that lands in the audit trail verbatim.
 */
export interface DocumentActionsProps {
  /** The document's current status (drives which verdicts are offered). */
  documentStatus: string;
  /** The document's fields, from which blocking conditions are computed. */
  fields: FieldRecord[];
  /** The document whose verdict these buttons record. */
  documentId: string;
}

/** The backend's CONFIDENCE threshold; mirrored here for display only. */
const CONFIDENCE_THRESHOLD = 0.75;

/**
 * The invoice contract's required roles and their key aliases — the TS
 * twin of `_INVOICE_*` in `app/domain/field_schema.py` (keep in sync;
 * the parity tests pin the agreement). A role is satisfied when ANY of
 * its aliases is present.
 */
const REQUIRED_ROLES: Record<string, readonly string[]> = {
  identifier: ['invoice_number', 'bill_number', 'bill_no', 'bill_id'],
  total: ['invoice_total', 'total_amount', 'grand_total'],
  date: ['date', 'due_date', 'invoice_date', 'bill_date'],
};

/** One blocking condition: a machine code plus optional role context. */
interface Blocker {
  code: 'required_fields_unresolved' | 'required_field_missing' | 'low_confidence_fields_unresolved';
  /** For required_field_missing: the roles no field carries. */
  missingRoles?: string[];
}

function computeBlockers(fields: FieldRecord[]): Blocker[] {
  const requiredUnresolved = fields.some(
    (field) => field.is_required && !['accepted', 'corrected'].includes(field.review_status),
  );
  const presentKeys = new Set(fields.map((field) => field.field_key));
  const missingRoles = Object.entries(REQUIRED_ROLES)
    .filter(([, aliases]) => !aliases.some((alias) => presentKeys.has(alias)))
    .map(([role]) => role);
  const lowConfidencePending = fields.some(
    (field) => field.confidence < CONFIDENCE_THRESHOLD && field.review_status === 'pending',
  );
  const blockers: Blocker[] = [];
  if (requiredUnresolved) {
    blockers.push({ code: 'required_fields_unresolved' });
  }
  if (missingRoles.length > 0) {
    blockers.push({ code: 'required_field_missing', missingRoles });
  }
  if (lowConfidencePending) {
    blockers.push({ code: 'low_confidence_fields_unresolved' });
  }
  return blockers;
}

/** Human-readable copy for each machine-readable blocker code. */
function blockerCopy(blocker: Blocker): string {
  switch (blocker.code) {
    case 'required_fields_unresolved':
      return 'Required fields without an accepted or corrected value.';
    case 'required_field_missing':
      return `No extracted field carries the required ${blocker.missingRoles?.join(' and ')} information — re-run extraction or approve with the value added.`;
    case 'low_confidence_fields_unresolved':
      return 'Low-confidence fields still awaiting review.';
  }
}

/** Human-readable copy for a server refusal's blocker payload. */
function refusalCopy(blockers: string[], missingRoles: string[]): string[] {
  return blockers.map((code) => {
    if (code === 'required_field_missing') {
      return `No extracted field carries the required ${missingRoles.join(' and ')} information — re-run extraction or approve with the value added.`;
    }
    if (code === 'required_fields_unresolved') {
      return 'Required fields without an accepted or corrected value.';
    }
    if (code === 'low_confidence_fields_unresolved') {
      return 'Low-confidence fields still awaiting review.';
    }
    return code;
  });
}

export function DocumentActions({ documentStatus, fields, documentId }: DocumentActionsProps) {
  const [isRejecting, setIsRejecting] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  /** The server's own reasons, shown when a refusal reaches the panel. */
  const [refusalReasons, setRefusalReasons] = useState<string[]>([]);

  const approveDocument = useApproveDocument(documentId);
  const rejectDocument = useRejectDocument(documentId);

  const reviewable = documentStatus === 'needs_review' || documentStatus === 'ready_for_review';
  const blockers = computeBlockers(fields);
  const approvable = blockers.length === 0;

  function handleApprove() {
    approveDocument.mutate(undefined, {
      onSuccess: () => {
        setRefusalReasons([]);
        toast.success('Document approved — export is now available.');
      },
      onError: (error) => {
        const reasons =
          error instanceof ApiError && error.code === 'APPROVAL_BLOCKED'
            ? refusalCopy(
                ((error.details as { blockers?: string[] })?.blockers ?? []) as string[],
                ((error.details as { missing_required_roles?: string[] })?.missing_required_roles ??
                  []) as string[],
              )
            : [];
        setRefusalReasons(reasons);
        const reason = reasons.length > 0 ? ` Blocked: ${reasons.join(' ')}` : '';
        toast.error(`Approval failed.${reason}`);
      },
    });
  }

  function handleReject() {
    rejectDocument.mutate(
      { reason: rejectReason === '' ? undefined : rejectReason },
      {
        onSuccess: () => {
          setIsRejecting(false);
          setRejectReason('');
          toast.success('Document rejected.');
        },
        onError: (error) => {
          toast.error(error instanceof Error ? error.message : 'Rejection failed.');
        },
      },
    );
  }

  if (!reviewable) {
    return (
      <div className="border border-rule bg-paper p-4">
        <p className="text-sm text-ink-muted">
          This document is {documentStatus.replace('_', ' ')} — the review verdict is closed.
        </p>
      </div>
    );
  }

  return (
    <div className="border border-rule bg-paper p-4">
      <div className="flex flex-col gap-3">
        {refusalReasons.length > 0 ? (
          <div className="border border-rule bg-paper-muted p-3">
            <p className="text-xs font-semibold text-ink">The server refused approval:</p>
            <ul className="mt-2 space-y-1">
              {refusalReasons.map((reason) => (
                <li key={reason} className="flex items-center gap-2 text-xs text-ink-muted">
                  <Badge variant="status-rejected">refused</Badge>
                  {reason}
                </li>
              ))}
            </ul>
          </div>
        ) : blockers.length > 0 ? (
          <div className="border border-rule bg-paper-muted p-3">
            <p className="text-xs font-semibold text-ink">Approval is blocked until:</p>
            <ul className="mt-2 space-y-1">
              {blockers.map((blocker, index) => (
                <li key={`${blocker.code}-${index}`} className="flex items-center gap-2 text-xs text-ink-muted">
                  <Badge variant="status-rejected">blocked</Badge>
                  {blockerCopy(blocker)}
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="text-xs text-ink-muted">
            Every field is resolved and all required information is present — approval will certify
            the reviewed data.
          </p>
        )}

        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={!approvable || approveDocument.isPending}
            onClick={handleApprove}
          >
            {approveDocument.isPending ? 'Approving…' : 'Approve document'}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={rejectDocument.isPending}
            onClick={() => setIsRejecting((r) => !r)}
          >
            {isRejecting ? 'Cancel rejection' : 'Reject document'}
          </Button>
        </div>

        {isRejecting ? (
          <div className="space-y-2 border border-rule bg-paper-muted p-3">
            <Label htmlFor={`reject-reason-${documentId}`}>Reason (optional)</Label>
            <Input
              id={`reject-reason-${documentId}`}
              type="text"
              value={rejectReason}
              onChange={(event) => setRejectReason(event.target.value)}
              placeholder="Why the extraction is unusable"
            />
            <Button
              variant="outline"
              size="sm"
              disabled={rejectDocument.isPending}
              onClick={handleReject}
            >
              {rejectDocument.isPending ? 'Rejecting…' : 'Confirm rejection'}
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
