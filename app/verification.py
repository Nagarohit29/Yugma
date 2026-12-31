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


def agree(left, right, tolerance=0.005):
    """Compare every ordered group and measure, preserving ties and nulls."""
    if not left or not right or len(left) != len(right) or not isfinite(tolerance) or tolerance < 0:
        return False
    try:
        for a, b in zip(left, right, strict=True):
            if a.keys() != b.keys() or a.get("label") != b.get("label"):
                return False
            for count in ("sample_size", "ties_omitted"):
                if count in a:
                    sizes = (a[count], b[count])
                    if any(type(n) is not int or n < 1 for n in sizes) or sizes[0] != sizes[1]:
                        return False
            fields = ["value", "revenue"] if "revenue" in a else ["value"]
            for key in fields:
                if abs(number(a[key]) - number(b[key])) > Decimal(str(tolerance)):
                    return False
    except (KeyError, ValueError, TypeError, ArithmeticError):
        return False
    return True
