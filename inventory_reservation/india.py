"""India-locale formatting helpers for user-facing values."""

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def format_indian_number(value: int) -> str:
    """Group an integer using Indian lakh/crore digit grouping."""
    number = str(abs(value))
    if len(number) <= 3:
        grouped = number
    else:
        grouped = number[-3:]
        number = number[:-3]
        while number:
            grouped = number[-2:] + "," + grouped
            number = number[:-2]
    return ("-" if value < 0 else "") + grouped


def format_inr(amount: Decimal | int | str) -> str:
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    whole, fraction = format(value.copy_abs(), "f").split(".")
    grouped = format_indian_number(int(whole))
    sign = "-" if value < 0 else ""
    return f"{sign}₹{grouped}.{fraction}"


def format_ist(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("A timezone-aware datetime is required")
    return value.astimezone(IST).strftime("%d/%m/%Y %H:%M IST")
