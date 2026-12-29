# docextract-ai/apps/api/app/workers/persistence.py

"""Result persistence: turn an ExtractionResult into database rows.

The worker's write step. A result's in-memory shape (``ExtractedField``
with a union ``value``) is mapped onto the Phase 3 typed columns:
``value_text``/``value_number``/``value_date``/``value_json`` — the
schema's answer to "one value, many possible types" without a per-type
table. Deletion first makes the step idempotent: a retried job that
already wrote a partial result set never leaves stale rows behind,
because retries and fresh runs take exactly the same path — delete, then
write what is true now.

Vision models return typed values as strings ("₹1086", "01/06/2026"),
so the string branch parses before routing (ADR-006): date-shaped
strings land in ``value_date``, numeric and monetary strings in
``value_number``, boolean words and everything else stay ``value_text``
— the reviewer sees the document's own vocabulary, never a machine
1/0. Mojibake control characters (``\\u0015`` for ₹, from PDF text
layers that lack a proper /ToUnicode map) are translated back to their
currency symbols before that parse, so a repaired value routes exactly
like a cleanly-read one.
"""

import datetime
import decimal
import re
from typing import Any

import structlog
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Document, ExtractedField, ExtractedTable, ExtractionJob
from app.domain.enums import FieldReviewStatus
from app.domain.field_schema import required_field_keys
from app.schemas.extraction import ExtractionResult

logger = structlog.get_logger(__name__)

# Currency symbols a vision model may glue onto a number ("₹ 17.4",
# "$1,250.50"). The numeric remainder must still match the strict shape —
# Decimal alone would also accept "NaN"/"Infinity", which are not amounts.
_CURRENCY_PREFIX_PATTERN = re.compile(r"^[$€£₹¥]\s*")
_NUMERIC_STRING_PATTERN = re.compile(r"^-?\d+(?:,\d{3})*(?:\.\d+)?$")

# Date formats vision models read off page images, most precise first.
# Day-first on purpose: the deployment's invoices are ₹-denominated and
# DD/MM/YYYY is that locale's convention (ADR-006).
_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",  # 2026-06-01 — ISO, what the schema itself demands
    "%d/%m/%Y",  # 01/06/2026 — day-first with slashes
    "%d-%m-%Y",  # 06-01-2026 — day-first with dashes
    "%d %b %Y",  # 1 Jun 2026 — the model reading a date off the page
)

# Common mojibake patterns from PDF text extraction / LLM output.
# PDF text layers and OCR sometimes produce control characters in
# place of currency symbols. This mapping covers the most common
# patterns observed in Indian invoices (₹), European invoices (€, £),
# and US invoices ($).
_MOJIBAKE_REPLACEMENTS: dict[str, str] = {
    "\u0015": "₹",  # NAK control char → Indian Rupee
    "\u0016": "€",  # SYN control char → Euro
    "\u0017": "£",  # ETB control char → Pound Sterling
    "\u0018": "$",  # CAN control char → US Dollar
    "\u0019": "¥",  # EM control char → Yen/Yuan
}


def _sanitize_text_value(value: str | None) -> str | None:
    """Replace common mojibake from PDF text extraction.

    PDF text layers and OCR sometimes produce control characters in
    place of currency symbols. This function maps the most common
    patterns to their intended symbols. If the value is None or doesn't
    contain mojibake, it passes through unchanged.
    """
    if value is None:
        return None
    for mojibake, replacement in _MOJIBAKE_REPLACEMENTS.items():
        value = value.replace(mojibake, replacement)
    return value


def _parse_number_string(text: str) -> decimal.Decimal | None:
    """Return the Decimal a numeric or monetary string carries, or None.

    A leading currency symbol and thousands separators are stripped
    first; anything that is not strictly numeric after that (including
    "NaN" and "Infinity", which ``Decimal`` would happily construct) is
    not an amount and returns None.
    """
    candidate = _CURRENCY_PREFIX_PATTERN.sub("", text, count=1)
    if not _NUMERIC_STRING_PATTERN.match(candidate):
        return None
    return decimal.Decimal(candidate.replace(",", ""))


def _parse_date_string(text: str) -> datetime.date | None:
    """Return the date a date-shaped string represents, or None."""
    for date_format in _DATE_FORMATS:
        try:
            return datetime.datetime.strptime(text, date_format).date()
        except ValueError:
            continue
    return None


def _column_value(value: str | float | dict[str, Any] | None) -> dict[str, Any]:
    """Map one wire ``value`` union onto the typed value columns.

    The mapping follows the value's runtime type: numbers land in
    ``value_number`` (Quantized for Numeric), dicts land in
    ``value_json``, everything else (strings) is parsed — dates to
    ``value_date``, numeric/monetary shapes to ``value_number``, boolean
    words and the rest to ``value_text``. A None value stays all-None:
    a field with no value is a field a reviewer must fill, not a zero.
    """
    if isinstance(value, bool):
        # bool is an int subclass; treating True as 1 in value_number
        # would corrupt the meaning. Strings keep booleans honest.
        return {"value_text": str(value)}
    if isinstance(value, (int, float)):
        return {"value_number": decimal.Decimal(str(value))}
    if isinstance(value, dict):
        return {"value_json": value}
    if value is None:
        return {}

    if isinstance(value, str):
        # Sanitize before parsing: a repaired "₹1086" must follow the same
        # routing as a cleanly-read one, so mojibake never changes which
        # typed column a value lands in.
        sanitized = _sanitize_text_value(value)
        # Strings are where weak vision models hide typed values: strip a
        # currency prefix, then try the numeric shape, then the date shapes.
        # Boolean words ("PAID", "true") deliberately fall through to text:
        # the typed columns carry auditable values, not a machine 1/0, and a
        # parse that fails is a value a reviewer reads as-is (ADR-006).
        if sanitized is None:
            return {}
        number = _parse_number_string(sanitized)
        if number is not None:
            return {"value_number": number}
        date_value = _parse_date_string(sanitized)
        if date_value is not None:
            return {"value_date": date_value}
        return {"value_text": sanitized}


def persist_extraction_results(
    session: Session,
    job: ExtractionJob,
    document: Document,
    result: ExtractionResult,
    settings: Settings,
) -> None:
    """Replace the document's extracted rows with this result's rows.

    Deletion runs inside the same transaction as the inserts, so a
    crash between them rolls both back: a partial result is never
    visible. The delete-then-insert pair is what makes retries safe
    without a separate cleanup job.

    Args:
        session: The worker's session (caller owns commit).
        job: The job whose result is being persisted (fields carry job_id).
        document: The document the fields belong to.
        result: The provider's result for this run.
        settings: Application settings (signature parity with the
            processing step; threshold routing happens there).
    """
    session.execute(delete(ExtractedField).where(ExtractedField.job_id == job.id))
    session.execute(delete(ExtractedTable).where(ExtractedTable.job_id == job.id))

    # Required-ness comes from the document-type schema (one definition,
    # every provider) — never from the provider, whose field DTO does not
    # carry it. The run's own type prediction is authoritative; the
    # document's existing classification is the fallback (e.g. a
    # re-extraction whose provider returns no prediction). Without this
    # stamp every row reads is_required=False and the approval gate's
    # required-field blocker can never fire.
    document_type = (
        result.document_type_prediction.type
        if result.document_type_prediction is not None
        else document.document_type
    )
    required_keys = required_field_keys(document_type)

    for field in result.fields:
        session.add(
            ExtractedField(
                organization_id=job.organization_id,
                document_id=job.document_id,
                job_id=job.id,
                field_key=field.key,
                field_label=field.label,
                confidence=decimal.Decimal(str(field.confidence)),
                source=field.source,
                page_number=field.page_number,
                evidence_span=field.evidence_span,
                review_status=FieldReviewStatus.PENDING,
                is_required=field.key in required_keys,
                **_column_value(field.value),
            )
        )

    for index, table in enumerate(result.tables):
        session.add(
            ExtractedTable(
                organization_id=job.organization_id,
                document_id=job.document_id,
                job_id=job.id,
                table_index=index,
                headers_json=list(table.headers),
                rows_json=[list(row) for row in table.rows],
                confidence=decimal.Decimal(str(table.confidence)),
                source=table.source,
                page_number=table.page_number,
                review_status=FieldReviewStatus.PENDING,
            )
        )
    session.flush()

    logger.info(
        "extraction_results_persisted",
        job_id=str(job.id),
        document_id=str(document.id),
        field_count=len(result.fields),
        table_count=len(result.tables),
        document_type=document_type,
        required_fields=sorted(required_keys & {f.key for f in result.fields}),
    )
