"""Decimal money helpers: parsing, rounding to cents, exact allocation, formatting."""

from __future__ import annotations

from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0")


def to_decimal(value: object) -> Decimal:
    """Parse a money or rate value. Floats go through str() so 8.5 stays 8.5."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError(f"not a number: {value!r}")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    text = str(value).strip().replace(",", "").replace("$", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"not a number: {value!r}") from exc


def cents(value: Decimal) -> Decimal:
    """Round half away from zero to whole cents."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def allocate(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Split ``total`` (in cents) across ``weights`` so the parts sum exactly to ``total``.

    Largest-remainder method: every part gets its floored share in cents, then the
    leftover cents go one each to the parts with the largest remainders (ties go to
    the earlier part). Negative totals are split as the negative of the positive split.
    """
    if not weights:
        raise ValueError("allocate needs at least one weight")
    if any(w < 0 for w in weights):
        raise ValueError("weights must be non-negative")
    total = cents(total)
    if total < 0:
        return [-p for p in allocate(-total, weights)]
    wsum = sum(weights, ZERO)
    if wsum == 0:
        raise ValueError("weights sum to zero")
    total_cents = int(total * 100)
    raw = [Decimal(total_cents) * w / wsum for w in weights]
    floors = [int(r.to_integral_value(rounding=ROUND_FLOOR)) for r in raw]
    left = total_cents - sum(floors)
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - floors[i]), i))
    for i in order[:left]:
        floors[i] += 1
    return [Decimal(f) / 100 for f in floors]


def fmt(value: Decimal, places: int = 0) -> str:
    """Thousands-separated amount, minus sign for negatives."""
    q = Decimal(1).scaleb(-places) if places else Decimal(1)
    v = value.quantize(q, rounding=ROUND_HALF_UP)
    if v == 0:
        v = abs(v)
    return f"{v:,}"


def money_str(value: Decimal) -> str:
    """Canonical two-decimal string for JSON and CSV."""
    v = cents(value)
    if v == 0:
        v = abs(v)
    return f"{v:.2f}"
