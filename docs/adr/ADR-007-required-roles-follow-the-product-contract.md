# ADR-007: Required Field Roles Follow the Product Contract

- **Status:** Accepted
- **Date:** 2026-12-30
- **Builds on:** the required-field schema (`app/domain/field_schema.py`) and the approval missing-role blocker (`app/services/approval.py :: _missing_required_roles`)

## Context

The required-field schema (introduced with the vision-path approval fix) defined the invoice's required roles as identifier / total / date / **vendor**. The vendor role was carried over from the mock provider's confidence-floor inputs, not from the product contract: FR-016 names the invoice's fields as "invoice number, issue date, due date, total amount" — identifier, date, total — and **"vendor" appears nowhere in the product contract as a required field** (the only contract mention of "vendor" is risk R-08, where it means a third-party company).

Live documents then proved the mismatch is not theoretical. Two real vision-extracted restaurant bills (documents `5c214930-64f7-423e-982e-503006ad4129` and `eb6f11d5-56da-41df-8b21-1903b5ddb557`, source `invoice-dbeTpR2503.pdf`) emitted no vendor spelling at all — on a restaurant bill the vendor is the **letterhead** ("Apna Billbook"), not a labeled field — and both were refused approval with `required_field_missing: ["vendor"]` (doc 2 additionally and correctly for `["total"]`: its run produced no total-role key). Meanwhile the review UI showed "Every field is resolved", because the client's blocker mirror knew nothing of the missing-role blocker.

A second, independent defect surfaced in the same incident: the client and the server disagreed about eligibility. The server enforced three blockers; the client's mirror implemented only the original two, so the UI claimed readiness the server would refuse.

## Decision

1. **Required roles follow the product contract.** The invoice contract's required roles are **identifier** (invoice number / bill number / bill no / bill id), **total** (invoice total / total amount / grand total), and **date** (date / due date / invoice date / bill date). The vendor role is removed from the required set; `vendor_name` remains a valid optional extraction key. The missing-role blocker is **not** weakened — it still refuses approval when any contracted role has no matching field.
2. **One eligibility truth, two synced implementations.** The server owns enforcement (`check_approval_eligibility` + `ApprovalBlockedException` with `blockers` and `missing_required_roles`); the review UI mirrors the same predicate over the live field rows for display, with a shared parity fixture table asserted on both sides of the wire (`TestEligibilityParity` server-side, `computeBlockers` parity client-side). A refusal renders its `details.blockers` as human-readable reasons instead of a generic message.
3. **A 409 is a refusal, not a retry prompt.** The approve mutation never auto-retries a 409 (TanStack v5 mutations already default to no retry; the option is stated explicitly with the rationale).

## Rationale

- FR-016 is the scope document; the schema's job is to enforce it, not to extend it. A required set the contract never authorized turned "extract the defined fields" into "extract fields the product never asked for."
- The domain evidence is decisive: a restaurant bill's vendor is the letterhead. Requiring a vendor role made ordinary, perfectly readable invoices permanently unapprovable — the gate failed in the exact direction (blocking good documents) that gates must not.
- Removing the vendor role is **not** gate-weakening: doc `eb6f11d5` remains refused because it lacks a total — the contract's actual requirement — and the refusal now names it. Doc `5c214930` becomes approvable because it satisfies the contract as written.
- Vendor names remain welcome as optional extracted values; provider vocabulary work to read letterheads is a possible future enhancement (see the open vocabulary-drift decision), not this decision.

## Consequences

- Invoices without a vendor key approve once identifier/total/date are resolved; documents genuinely missing a total or date stay blocked, with the missing role named in the refusal.
- The client mirror and the server schema can still drift in the future; the parity fixture tables are the tripwire, and any new required role must land in `field_schema.py`, the client mirror, and both parity tables in one commit.
- The two live restaurant-bill documents become approvable once their present required rows (identifier/total/date) are accepted.
