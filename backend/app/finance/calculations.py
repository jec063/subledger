from calendar import monthrange
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from zoneinfo import ZoneInfo

from fastapi import HTTPException

MONTHS = {"MONTHLY": 1, "QUARTERLY": 3, "SEMIANNUAL": 6, "ANNUAL": 12}


def local_day(zone: str, instant: datetime) -> date:
    return instant.astimezone(ZoneInfo(zone)).date()


def price(raw: str, currency: str) -> Decimal:
    if len(raw.partition(".")[2]) > (0 if currency == "JPY" else 2):
        raise HTTPException(422, "Too many decimal places for currency")
    return Decimal(raw)


def money(value: Decimal, currency: str) -> str:
    with localcontext() as ctx:
        ctx.prec = 48
        return format(
            value.quantize(
                Decimal("1" if currency == "JPY" else "0.01"), rounding=ROUND_HALF_UP
            ),
            "f",
        )


def monthly(annual: Decimal, currency: str) -> str:
    with localcontext() as ctx:
        ctx.prec = 48
        return money(annual / 12, currency)


def costs(unit: Decimal, quantity: int, frequency: str) -> tuple[Decimal, Decimal]:
    period = unit * quantity
    return period, period * (12 // MONTHS[frequency])


def anniversary(anchor: date, months: int) -> date:
    year, month = divmod(anchor.year * 12 + anchor.month - 1 + months, 12)
    return date(year, month + 1, min(anchor.day, monthrange(year, month + 1)[1]))


def next_due(anchor: date, frequency: str, on: date, stop: date | None) -> date | None:
    step = MONTHS[frequency]
    distance = (on.year - anchor.year) * 12 + on.month - anchor.month
    offset = max(1, distance // step) * step
    due = anniversary(anchor, offset)
    if due < on:
        due = anniversary(anchor, offset + step)
    return due if stop is None or due < stop else None
