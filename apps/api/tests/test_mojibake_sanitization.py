# docextract-ai/apps/api/tests/test_mojibake_sanitization.py

"""Mojibake sanitization: control characters → currency symbols.

PDF text layers without a proper /ToUnicode map (common on OCR'd
invoices) emit control characters where currency symbols belong — the
observed real-world case was ``\\u0015`` (NAK) where the page shows ₹.
The sanitizer maps the observed patterns back, before typed routing,
so a repaired "₹1086" follows the same path as a cleanly-read one.
"""

import decimal

from app.workers.persistence import _column_value, _sanitize_text_value


def test_nak_maps_to_rupee() -> None:
    """The observed invoice case: \u0015 is ₹ on an Indian invoice."""
    assert _sanitize_text_value("\u00151086") == "₹1086"


def test_other_currency_mojibake_maps() -> None:
    """The other four patterns from the same control-character family."""
    assert _sanitize_text_value("\u0016") == "€"
    assert _sanitize_text_value("\u0017") == "£"
    assert _sanitize_text_value("\u0018") == "$"
    assert _sanitize_text_value("\u0019") == "¥"


def test_none_passes_through() -> None:
    """None (no value) is not mojibake and not a string."""
    assert _sanitize_text_value(None) is None


def test_clean_value_is_unchanged() -> None:
    """No control characters → byte-identical passthrough."""
    assert _sanitize_text_value("₹1086") == "₹1086"
    assert _sanitize_text_value("PAID") == "PAID"


def test_column_value_sanitizes_before_routing() -> None:
    """A mojibake amount routes like a cleanly-read one: value_number.

    Without the repair, "\u00151086" matches neither the currency
    prefix nor the numeric shape and lands in value_text as mojibake;
    with it, "₹1086" is an ordinary monetary string.
    """
    assert _column_value("\u00151086") == {"value_number": decimal.Decimal(1086)}


def test_non_numeric_mojibake_keeps_the_symbol_in_text() -> None:
    """A value that is not purely an amount keeps its repaired symbol."""
    assert _column_value("\u0015 1,250.50 (incl. taxes)") == {
        "value_text": "₹ 1,250.50 (incl. taxes)"
    }
