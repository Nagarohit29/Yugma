from decimal import Decimal, InvalidOperation
from math import isfinite


def number(value):
    if isinstance(value, bool) or value is None:
        raise ValueError("Missing numeric value")
    try:
        result = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation as err:
        raise ValueError("Invalid numeric value") from err
    if not result.is_finite():
        raise ValueError("Nonfinite")
    return result


def rows_agree(a, b, tolerance):
    if a.keys() != b.keys() or a.get("label") != b.get("label"):
        return False
    for key in ("sample_size", "ties_omitted"):
        if key in a:
            counts = (a[key], b[key])
            if any(type(n) is not int or n < 1 for n in counts) or counts[0] != counts[1]:
                return False
    fields = ("value", "revenue") if "revenue" in a else ("value",)
    return all(abs(number(a[key]) - number(b[key])) <= tolerance for key in fields)


def agree(left, right, tolerance=0.005):
    """Compare every ordered group and measure, preserving ties and nulls."""
    if not left or not right or len(left) != len(right) or not isfinite(tolerance) or tolerance < 0:
        return False
    try:
        limit = Decimal(str(tolerance))
        return all(rows_agree(a, b, limit) for a, b in zip(left, right, strict=True))
    except (KeyError, ValueError, TypeError, ArithmeticError):
        return False
