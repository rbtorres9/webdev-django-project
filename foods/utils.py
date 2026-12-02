import json
import re

# fractions for ingredient quantities 
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

KEY_PREFIX = re.compile(r'^"\w+"\s*:\s*')


def strip_json_wrapping(text):
    """Remove a leading "key": and a trailing comma from a pasted JSON line."""
    raw = text.strip().rstrip(",").strip()
    return KEY_PREFIX.sub("", raw)


def unwrap_json_string(text):
    """If text is a pasted JSON string value, return the plain string; otherwise return it unchanged."""
    raw = strip_json_wrapping(text)
    if not (len(raw) >= 2 and raw.startswith('"') and raw.endswith('"')):
        return text
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return text
    if not isinstance(value, str):
        return text
    return " ".join(value.split())


def format_instruction_list(text):
    """If text is a pasted JSON list of steps, return numbered lines; otherwise return it unchanged."""
    raw = strip_json_wrapping(text)
    if not raw.startswith("["):
        return text
    try:
        steps = json.loads(raw)
    except json.JSONDecodeError:
        return text
    if not isinstance(steps, list) or not all(isinstance(s, str) for s in steps):
        return text
    steps = [" ".join(s.split()) for s in steps if s.strip()]
    return "\n".join(f"{i}. {step}" for i, step in enumerate(steps, start=1))


# typed fraction characters -> plain text
FRACTION_CHARS = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4",
                  "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}


def parse_quantity(text):
    """'1 1/2', '1½', '1/2', '1.5' -> Decimal('1.500'). Raises ValueError if it isn't a positive amount."""
    s = str(text if text is not None else "")
    if "-" in s:
        raise ValueError
    for char, plain in FRACTION_CHARS.items():
        s = s.replace(char, f" {plain}")
    parts = s.split()
    if not 1 <= len(parts) <= 2 or (len(parts) == 2 and not parts[0].isdigit()):
        raise ValueError
    try:
        total = sum(Fraction(p) for p in parts)
    except ZeroDivisionError:
        raise ValueError
    amount = (Decimal(total.numerator) / Decimal(total.denominator)).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise ValueError
    return amount


def format_fraction(value):
    """Decimal('1.500') -> '1 1/2', Decimal('0.333') -> '1/3'; other amounts as plain decimals."""
    amount = Fraction(value)
    whole = int(amount)
    rest = amount - whole
    for d in (2, 3, 4, 8):
        n = round(rest * d)
        if n == 0 and not whole:
            continue                                   # e.g. 0.004: don't show "0"
        if abs(rest - Fraction(n, d)) <= Fraction(1, 200):
            if n == 0:
                return str(whole)
            if n == d:
                return str(whole + 1)                  # 0.999 -> "1"
            return f"{whole} {n}/{d}" if whole else f"{n}/{d}"
    return format(Decimal(value).normalize(), "f")
