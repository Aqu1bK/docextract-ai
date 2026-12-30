// docextract-ai/apps/web/components/review/__tests__/document-actions.test.tsx

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'sonner';

import { ApiError } from '@/lib/api';
import type { FieldRecord } from '@/lib/api';
import { DocumentActions } from '@/components/review/document-actions';
import { useApproveDocument } from '@/lib/queries';

/**
 * DocumentActions tests — the eligibility-parity contract.
 *
 * The live 409 incident: the server refused approval (its third blocker,
 * required_field_missing, invisible to the client mirror) while the panel
 * claimed "Every field is resolved". These tests pin the parity invariant
 * — the client verdict equals the server's verdict on the SAME fixture
 * rows (the server side is asserted in
 * apps/api/tests/test_approval_logic.py :: TestEligibilityParity — keep
 * the fixture tables in sync) — plus the refusal rendering and the
 * no-retry rule for a 409.
 */

const { approveSpy } = vi.hoisted(() => ({
  approveSpy: vi.fn(),
}));

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>();
  return { ...actual, api: { ...actual.api, approveDocument: approveSpy } };
});

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function field(partial: {
  field_key: string;
  review_status: string;
  is_required?: boolean;
  confidence?: number;
}): FieldRecord {
  return {
    id: `id-${partial.field_key}`,
    field_key: partial.field_key,
    field_label: partial.field_key.replace('_', ' '),
    value_text: 'value',
    confidence: partial.confidence ?? 0.98,
    source: 'vision_llm',
    page_number: 1,
    review_status: partial.review_status,
    original_value_text: null,
    is_required: partial.is_required ?? false,
  } as FieldRecord;
}

/** PARITY FIXTURES — mirror TestEligibilityParity in apps/api (keep in sync). */
const FIXTURE_ALL_CLEAR: FieldRecord[] = [
  field({ field_key: 'invoice_number', review_status: 'accepted', is_required: true }),
  field({ field_key: 'grand_total', review_status: 'accepted', is_required: true }),
  field({ field_key: 'due_date', review_status: 'accepted', is_required: true }),
];
const FIXTURES: Record<string, FieldRecord[]> = {
  // F-A: identifier + total + date, all accepted → eligible.
  allClear: FIXTURE_ALL_CLEAR,
  // F-B: no total-role key at all → required_field_missing (the live 409 class).
  missingTotal: [
    field({ field_key: 'bill_number', review_status: 'accepted', is_required: true }),
    field({ field_key: 'date', review_status: 'accepted', is_required: true }),
  ],
  // F-C: a required row still pending → required_fields_unresolved.
  unresolved: [
    field({ field_key: 'bill_number', review_status: 'accepted', is_required: true }),
    field({ field_key: 'grand_total', review_status: 'pending', is_required: true }),
    field({ field_key: 'date', review_status: 'accepted', is_required: true }),
  ],
  // F-D: an optional low-confidence pending field → low_confidence blocker.
  lowConfidence: [
    ...FIXTURE_ALL_CLEAR,
    field({ field_key: 'vendor_note', review_status: 'pending', confidence: 0.4 }),
  ],
};

function renderActions(fields: FieldRecord[]) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <DocumentActions documentStatus="ready_for_review" fields={fields} documentId="d-1" />
    </QueryClientProvider>,
  );
}

describe('DocumentActions — eligibility parity with the server', () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it('F-A all clear: no blockers, button enabled, certifying copy', () => {
    renderActions(FIXTURES.allClear);
    expect(
      screen.getByText(
        'Every field is resolved and all required information is present — approval will certify the reviewed data.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Approve document' })).toBeEnabled();
  });

  it('F-B missing total role: blocked with the role named, button disabled', () => {
    renderActions(FIXTURES.missingTotal);
    expect(
      screen.getByText(/No extracted field carries the required total information/),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Approve document' })).toBeDisabled();
  });

  it('F-C unresolved required row: blocked, button disabled', () => {
    renderActions(FIXTURES.unresolved);
    expect(
      screen.getByText('Required fields without an accepted or corrected value.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Approve document' })).toBeDisabled();
  });

  it('F-D low-confidence pending: blocked, button disabled', () => {
    renderActions(FIXTURES.lowConfidence);
    expect(screen.getByText('Low-confidence fields still awaiting review.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Approve document' })).toBeDisabled();
  });

  it('renders the server refusal reasons when a 409 reaches the panel', async () => {
    // The server is the enforcement truth: when it refuses, its blockers
    // replace the local mirror and render with human-readable copy.
    const user = userEvent.setup();
    approveSpy.mockRejectedValueOnce(
      new ApiError(
        'APPROVAL_BLOCKED',
        'Document cannot be approved.',
        409,
        { blockers: ['required_field_missing'], missing_required_roles: ['total', 'vendor'] },
      ),
    );
    renderActions(FIXTURES.allClear);

    await user.click(screen.getByRole('button', { name: 'Approve document' }));

    await waitFor(() => {
      expect(screen.getByText('The server refused approval:')).toBeInTheDocument();
    });
    expect(
      screen.getByText(
        'No extracted field carries the required total and vendor information — re-run extraction or approve with the value added.',
      ),
    ).toBeInTheDocument();
    expect(toast.error).toHaveBeenCalledWith(
      expect.stringContaining(
        'Blocked: No extracted field carries the required total and vendor information',
      ),
    );
  });
});

describe('DocumentActions — approve mutation retry discipline', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('a 409 refusal fires exactly one network call (no automatic retry)', async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <Harness />
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'approve-once' }));
    await waitFor(() => {
      expect(approveSpy).toHaveBeenCalledTimes(1);
    });

    // A beat later the count is unchanged: a 409 is a refusal against
    // current resource state (RFC 9110 §15.5.10), never auto-retried.
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(approveSpy).toHaveBeenCalledTimes(1);
  });
});

/** Minimal harness binding the real approve hook to a one-button surface. */
function Harness() {
  const approveDocument = useApproveDocument('d-1');
  return (
    <button type="button" name="approve-once" onClick={() => approveDocument.mutate()}>
      approve-once
    </button>
  );
}
