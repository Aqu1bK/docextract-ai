# docextract-ai/apps/api/app/domain/field_schema.py

"""The per-document-type required-field schema: one definition, every provider.

Required-ness is a property of the DOCUMENT-TYPE contract — the fields a
downstream consumer cannot live without — not of the extraction backend
that happened to read the page. The same invoice gates approval the same
way whether the mock, the regex parser, or a vision LLM extracted it, so
the definition lives here once and the persistence write path stamps it
onto every row (``workers/persistence.py``); providers never carry it.
This is what closes the vision-path approval gap: vision field keys are
the model's own names, and without this schema no vision row could ever
block approval on a missing required value.

Keys are matched as EXACT aliases. Real invoices name the same role
differently across senders and extraction backends (``bill_number`` vs
``invoice_number``, ``grand_total`` vs ``total_amount``), so each role
lists the aliases observed in this repo's providers and live vision
output; a key outside the alias sets is optional. New aliases are a
one-line data change here, reviewed like any contract change.

The required set follows the PRODUCT CONTRACT, not extraction reality:
FR-016 names invoice number, issue date, due date, and total amount as
the invoice's fields (identifier / date / total). A "vendor" role was
briefly required here and removed (ADR-007): a real bill's vendor is
the letterhead — a restaurant bill names no vendor field at all — so
requiring it made ordinary invoices permanently unapprovable. Vendor
names remain welcome as optional extracted values.
"""

from functools import cache

# The roles an invoice cannot be missing, each with the aliases the
# providers and live vision output have used for it.
#
# Audit notes (2026-12-30, against live vision exports a63894ff and
# 5c214930/eb6f11d5 — the provider's actual emitted vocabularies):
# - The vision model names the invoice date with the BARE key ``date`` —
#   in the date role.
# - ``subtotal``/``item_total``/``paid_amount``/``full_charge*`` stay
#   OPTIONAL deliberately: partial and payment totals are absent from
#   many legitimate invoices (unpaid, tax-exempt, no line-item
#   breakdown), and requiring them would block approval on good
#   documents — the opposite failure. Tax and party keys
#   (``cgst``/``sgst``/``customer_*``) are likewise not universal.
# - The vendor role was REMOVED (ADR-007): FR-016 never lists a vendor
#   field, and live restaurant bills carry the vendor as letterhead —
#   two such bills (5c214930, eb6f11d5) emitted no vendor spelling at
#   all and were refused approval solely for that invented requirement.
#   ``vendor_name`` stays a valid optional extraction key.
_INVOICE_IDENTIFIER = frozenset({"invoice_number", "bill_number", "bill_no", "bill_id"})
_INVOICE_TOTAL = frozenset({"invoice_total", "total_amount", "grand_total"})
_INVOICE_DATE = frozenset({"date", "due_date", "invoice_date", "bill_date"})

#: Document type → required key aliases. ``invoice`` is this product's
#: primary contract and the fallback for doc types without their own
#: entry: an unrecognized type keeps the approval gate strict rather
#: than silently disabling it. New document types are a data change
#: here plus their provider-side classifier vocabulary, nothing else.
REQUIRED_FIELDS_BY_DOC_TYPE: dict[str, frozenset[str]] = {
    "invoice": _INVOICE_IDENTIFIER | _INVOICE_TOTAL | _INVOICE_DATE,
}


@cache
def required_field_roles(document_type: str | None) -> dict[str, frozenset[str]]:
    """Return the document type's required roles with their key aliases.

    Roles — not raw keys — are the approval gate's unit of judgment: a
    role is satisfied when ANY of its aliases is present, so an invoice
    that says ``bill_number`` satisfies the identifier role exactly as
    one saying ``invoice_number`` does. The persistence stamping works
    per key (``required_field_keys``); the missing-role blocker works
    per role — a document that simply lacks every spelling of a required
    role must not pass approval silently.

    Args:
        document_type: Same resolution as ``required_field_keys`` — None
            and unknown values fall back to the ``invoice`` contract.

    Returns:
        ``{role_name: aliases}`` in canonical role order. Frozen alias
        sets; the dict is rebuilt per call from static data.
    """
    doc_type = (document_type or "").strip().lower()
    if doc_type == "invoice":
        return {
            "identifier": _INVOICE_IDENTIFIER,
            "total": _INVOICE_TOTAL,
            "date": _INVOICE_DATE,
        }
    # Unknown types fall back to the invoice contract's roles (the same
    # strictness required_field_keys applies), built from its key set.
    keys = required_field_keys(document_type)
    return {
        role: frozenset(aliases & keys)
        for role, aliases in (
            ("identifier", _INVOICE_IDENTIFIER),
            ("total", _INVOICE_TOTAL),
            ("date", _INVOICE_DATE),
        )
        if aliases & keys
    }


@cache
def required_field_keys(document_type: str | None) -> frozenset[str]:
    """Return the field keys the document type's contract marks required.

    Args:
        document_type: The document type from the extraction run's
            prediction (or the document's existing classification). None
            and unknown values fall back to the ``invoice`` contract.

    Returns:
        The exact field keys that must be resolved before the document
        may be approved. Frozen and cached: the schema is static data,
        and the persistence path calls this once per extraction run.
    """
    return REQUIRED_FIELDS_BY_DOC_TYPE.get(
        (document_type or "").strip().lower(), REQUIRED_FIELDS_BY_DOC_TYPE["invoice"]
    )
