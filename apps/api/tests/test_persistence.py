# docextract-ai/apps/api/tests/test_persistence.py

"""Unit tests for the persistence seam's typed value routing (Phase 10.5).

``_column_value`` is the boundary where an LLM's values become typed DB
columns: dates to ``value_date``, numeric and monetary strings to
``value_number``, boolean words and everything else stay ``value_text``.
The tests pin each ADR-006 routing rule — including the failure paths
("NaN", "Infinity", non-numeric text) that must fall through to text —
and the pre-existing runtime-type branches they extend.
"""

import datetime
import decimal

from app.workers.persistence import _column_value


class TestColumnValueRuntimeTypes:
    """The pre-existing runtime-type branches stay intact."""

    def test_bool_stays_text(self) -> None:
        """bool is never 1/0: the typed columns keep it honest as text."""
        assert _column_value(True) == {"value_text": "True"}

    def test_int_routes_to_number(self) -> None:
        assert _column_value(1086) == {"value_number": decimal.Decimal("1086")}

    def test_float_routes_to_number(self) -> None:
        assert _column_value(17.4) == {"value_number": decimal.Decimal("17.4")}

    def test_dict_routes_to_json(self) -> None:
        assert _column_value({"k": "v"}) == {"value_json": {"k": "v"}}

    def test_none_stays_all_none(self) -> None:
        """A valueless field is a field a reviewer fills, not a zero."""
        assert _column_value(None) == {}


class TestColumnValueStringParsing:
    """ADR-006: date/monetary/numeric strings route to typed columns."""

    def test_plain_numeric_string_routes_to_number(self) -> None:
        assert _column_value("1086") == {"value_number": decimal.Decimal("1086")}

    def test_decimal_numeric_string_routes_to_number(self) -> None:
        assert _column_value("17.4") == {"value_number": decimal.Decimal("17.4")}

    def test_negative_numeric_string_routes_to_number(self) -> None:
        assert _column_value("-42") == {"value_number": decimal.Decimal("-42")}

    def test_thousands_separated_number_routes_to_number(self) -> None:
        assert _column_value("1,250.50") == {"value_number": decimal.Decimal("1250.50")}

    def test_monetary_symbols_are_stripped_to_number(self) -> None:
        """₹1086, $1,250.50, € 99.99, ₹ 17.4 all carry numeric values."""
        assert _column_value("₹1086") == {"value_number": decimal.Decimal("1086")}
        assert _column_value("$1,250.50") == {"value_number": decimal.Decimal("1250.50")}
        assert _column_value("€ 99.99") == {"value_number": decimal.Decimal("99.99")}
        assert _column_value("₹ 17.4") == {"value_number": decimal.Decimal("17.4")}

    def test_iso_date_routes_to_value_date(self) -> None:
        assert _column_value("2026-06-01") == {"value_date": datetime.date(2026, 6, 1)}

    def test_dayfirst_slash_date_routes_to_value_date(self) -> None:
        assert _column_value("01/06/2026") == {"value_date": datetime.date(2026, 6, 1)}

    def test_dayfirst_dash_date_routes_to_value_date(self) -> None:
        assert _column_value("06-01-2026") == {"value_date": datetime.date(2026, 1, 6)}

    def test_written_date_routes_to_value_date(self) -> None:
        assert _column_value("1 Jun 2026") == {"value_date": datetime.date(2026, 6, 1)}

    def test_boolean_words_stay_text(self) -> None:
        """PAID/UNPAID/true/false are the document's vocabulary, not 1/0."""
        for word in ("PAID", "UNPAID", "true", "false"):
            assert _column_value(word) == {"value_text": word}

    def test_plain_text_stays_text(self) -> None:
        assert _column_value("INV-2026-001") == {"value_text": "INV-2026-001"}

    def test_nan_and_infinity_stay_text(self) -> None:
        """Decimal would happily construct them; they are not amounts."""
        assert _column_value("NaN") == {"value_text": "NaN"}
        assert _column_value("Infinity") == {"value_text": "Infinity"}
