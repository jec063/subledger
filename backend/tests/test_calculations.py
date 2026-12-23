from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.finance.calculations import costs, local_day, monthly, next_due


@pytest.mark.parametrize(
    ("freq", "price", "qty", "period", "annual", "month"),
    [
        ("MONTHLY", "15", 20, "300", "3600", "300.00"),
        ("QUARTERLY", "300", 1, "300", "1200", "100.00"),
        ("SEMIANNUAL", "900", 1, "900", "1800", "150.00"),
        ("ANNUAL", "2400", 1, "2400", "2400", "200.00"),
        ("ANNUAL", "100", 1, "100", "100", "8.33"),
        ("MONTHLY", "19.99", 1000000, "19990000", "239880000", "19990000.00"),
        (
            "MONTHLY",
            "999999999.99",
            1000000,
            "999999999990000",
            "11999999999880000",
            "999999999990000.00",
        ),
        ("QUARTERLY", "0", 1, "0", "0", "0.00"),
    ],
)
def test_costs(
    freq: str, price: str, qty: int, period: str, annual: str, month: str
) -> None:
    actual, total = costs(Decimal(price), qty, freq)
    assert (actual, total) == (Decimal(period), Decimal(annual))
    assert monthly(total, "AUD") == month


@pytest.mark.parametrize(
    ("anchor", "freq", "on", "expected"),
    [
        ("2024-01-31", "MONTHLY", "2024-02-01", "2024-02-29"),
        ("2025-01-31", "MONTHLY", "2025-03-01", "2025-03-31"),
        ("2025-01-30", "MONTHLY", "2025-03-01", "2025-03-30"),
        ("2024-02-29", "ANNUAL", "2025-02-28", "2025-02-28"),
        ("2024-02-29", "ANNUAL", "2028-01-01", "2028-02-29"),
        ("2025-02-28", "MONTHLY", "2025-03-01", "2025-03-28"),
        ("2025-10-31", "QUARTERLY", "2025-12-31", "2026-01-31"),
        ("2025-08-31", "SEMIANNUAL", "2026-01-01", "2026-02-28"),
    ],
)
def test_anchor(anchor: str, freq: str, on: str, expected: str) -> None:
    assert next_due(
        date.fromisoformat(anchor), freq, date.fromisoformat(on), None
    ) == date.fromisoformat(expected)


def test_local_calendar_and_rounding() -> None:
    instant = datetime(2026, 12, 31, 14, tzinfo=UTC)
    assert local_day("Australia/Sydney", instant) == date(2027, 1, 1)
    assert local_day("America/New_York", instant) == date(2026, 12, 31)
    assert monthly(Decimal("6"), "JPY") == "1"
    assert monthly(Decimal("0.06"), "AUD") == "0.01"
