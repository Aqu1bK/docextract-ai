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
"""

from functools import cache

# The roles an invoice cannot be missing, each with the aliases the
# providers and live vision output have used for it.
#
# Audit note (2026-12-30, against the live vision export a63894ff — the
# provider's actual emitted vocabulary: bill_number, grand_total, date,
# item_total, subtotal, paid_amount, customer_name, customer_contact,
# staff_name, time, payment_method, bill_status, created_by,
# customer_type, cgst, sgst, full_charge, full_charge_tax,
# amount_in_words): the vision model names the invoice date with the
# BARE key ``date`` — now in the date role. ``subtotal``/``item_total``/
# ``paid_amount``/``full_charge*`` stay OPTIONAL deliberately: partial
# and payment totals are absent from many legitimate invoices (unpaid,
# tax-exempt, no line-item breakdown), and requiring them would block
# approval on good documents — the opposite failure. Tax and party keys
# (``cgst``/``sgst``/``customer_*``) are likewise not universal. The
# vocabulary emits NO vendor-role alias at all; see the approval-gate
# follow-up on required roles with no matching field.
_INVOICE_IDENTIFIER = frozenset({"invoice_number", "bill_number", "bill_no", "bill_id"})
_INVOICE_TOTAL = frozenset({"invoice_total", "total_amount", "grand_total"})
_INVOICE_DATE = frozenset({"date", "due_date", "invoice_date", "bill_date"})
_INVOICE_VENDOR = frozenset({"vendor_name", "vendor", "seller_name", "supplier_name"})

#: Document type → required key aliases. ``invoice`` is this product's
#: primary contract and the fallback for doc types without their own
#: entry: an unrecognized type keeps the approval gate strict rather
#: than silently disabling it. New document types are a data change
#: here plus their provider-side classifier vocabulary, nothing else.
REQUIRED_FIELDS_BY_DOC_TYPE: dict[str, frozenset[str]] = {
    "invoice": _INVOICE_IDENTIFIER | _INVOICE_TOTAL | _INVOICE_DATE | _INVOICE_VENDOR,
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
            "vendor": _INVOICE_VENDOR,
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
            ("vendor", _INVOICE_VENDOR),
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
