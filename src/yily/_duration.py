"""Strict parsing of the duration grammar ``[-+]?([0-9]*(\\.[0-9]*)?[a-z]+)+``.
Errors are value-free: callers translate them into ``INVALID_VALUE``.
"""

import datetime

NANOSECONDS_PER_MICROSECOND = 1_000

# The eight accepted unit spellings, in nanoseconds.
_UNIT_NANOSECONDS: dict[str, int] = {
    "ns": 1,
    "us": 1_000,
    "µs": 1_000,  # U+00B5 micro sign
    "μs": 1_000,  # U+03BC Greek small letter mu
    "ms": 1_000_000,
    "s": 1_000_000_000,
    "m": 60 * 1_000_000_000,
    "h": 3_600 * 1_000_000_000,
}

MAX_INT64_NANOSECONDS = 2**63 - 1
# Negative durations may reach a magnitude of 2**63, the int64 minimum.
_MAX_MAGNITUDE_NANOSECONDS = 2**63

# 2**63 nanoseconds has 19 digits, so a longer integer part is out of range.
_MAX_INTEGER_DIGITS = 19

_ASCII_DIGITS = frozenset("0123456789")

# CPython's integer string conversion limit is configurable and can be disabled.
# Its minimum non-zero value is 640 digits.
# Using 600-digit chunks ensures int() stays below the limit when enabled,
_DECIMAL_CHUNK_DIGITS = 600


class DurationError(ValueError):
    """Raised when a duration cannot be parsed or exactly represented."""


def parse_duration(raw: str) -> datetime.timedelta:
    """Parse a duration into a timedelta, rejecting any value that microsecond
    resolution cannot hold exactly rather than rounding it."""
    numerator, scale = _parse_scaled(raw)
    divisor = NANOSECONDS_PER_MICROSECOND * 10**scale
    if numerator % divisor:
        raise DurationError("duration is not representable at microsecond precision")
    return datetime.timedelta(microseconds=numerator // divisor)


def parse_duration_nanoseconds(raw: str) -> int:
    """Parse a duration into exact signed int64 nanoseconds, rejecting any
    sub-nanosecond remainder."""
    numerator, scale = _parse_scaled(raw)
    divisor: int = 10**scale
    if numerator % divisor:
        raise DurationError("duration is not an exact number of nanoseconds")
    return numerator // divisor


def _parse_scaled(raw: str) -> tuple[int, int]:
    """Parse a duration into ``(numerator, scale)``, the exact value in
    nanoseconds being ``numerator / 10**scale``."""
    index = 0
    negative = False
    if raw[:1] in ("+", "-"):
        negative = raw[0] == "-"
        index = 1

    # Once the sign is consumed, a bare "0" is the only duration accepted
    # without a unit.
    if raw[index:] == "0":
        return 0, 0
    if index == len(raw):
        raise DurationError("invalid duration")

    total = 0
    scale = 0
    while index < len(raw):
        integer_text, fraction_text, index = _consume_number(raw, index)
        unit, index = _consume_unit(raw, index)
        value, value_scale = _component(integer_text, fraction_text, unit)

        # Bring both operands onto the finer of the two scales before summing.
        if value_scale > scale:
            total *= 10 ** (value_scale - scale)
            scale = value_scale
        elif value_scale < scale:
            value *= 10 ** (scale - value_scale)
        total += value

        if total > _MAX_MAGNITUDE_NANOSECONDS * 10**scale:
            raise DurationError("invalid duration")

    if negative:
        return -total, scale
    if total > MAX_INT64_NANOSECONDS * 10**scale:
        raise DurationError("invalid duration")
    return total, scale


def _consume_number(raw: str, index: int) -> tuple[str, str, int]:
    """Split the leading ``[0-9]*(\\.[0-9]*)?`` number into its integer and
    fractional digits."""
    start = index
    while index < len(raw) and raw[index] in _ASCII_DIGITS:
        index += 1
    integer_text = raw[start:index]

    fraction_text = ""
    if index < len(raw) and raw[index] == ".":
        index += 1
        start = index
        while index < len(raw) and raw[index] in _ASCII_DIGITS:
            index += 1
        fraction_text = raw[start:index]

    if not integer_text and not fraction_text:
        raise DurationError("invalid duration")
    return integer_text, fraction_text, index


def _consume_unit(raw: str, index: int) -> tuple[int, int]:
    """Split the leading unit, which runs until the next digit or decimal point,
    so a malformed number such as ``"1..5s"`` yields an empty unit."""
    start = index
    while index < len(raw) and raw[index] != "." and raw[index] not in _ASCII_DIGITS:
        index += 1
    if index == start:
        raise DurationError("missing unit in duration")
    unit = _UNIT_NANOSECONDS.get(raw[start:index])
    if unit is None:
        raise DurationError("unknown unit in duration")
    return unit, index


def _component(integer_text: str, fraction_text: str, unit: int) -> tuple[int, int]:
    """Convert one ``<number><unit>`` component into ``(numerator, scale)``,
    keeping the fractional part exact instead of truncating it."""
    # Padding carries no value, and stripping it keeps int() within its limit.
    integer_text = integer_text.lstrip("0")
    fraction_text = fraction_text.rstrip("0")
    if len(integer_text) > _MAX_INTEGER_DIGITS:
        raise DurationError("invalid duration")

    integer_part = int(integer_text) if integer_text else 0
    if integer_part > _MAX_MAGNITUDE_NANOSECONDS // unit:
        raise DurationError("invalid duration")

    scale = len(fraction_text)
    numerator = integer_part * unit * 10**scale
    if fraction_text:
        numerator += _decimal_integer(fraction_text) * unit
    if numerator > _MAX_MAGNITUDE_NANOSECONDS * 10**scale:
        raise DurationError("invalid duration")
    return numerator, scale


def _decimal_integer(digits: str) -> int:
    """Convert decimal digits in bounded chunks to avoid CPython's string limit."""
    value = 0
    for start in range(0, len(digits), _DECIMAL_CHUNK_DIGITS):
        chunk = digits[start : start + _DECIMAL_CHUNK_DIGITS]
        value = value * 10 ** len(chunk) + int(chunk)
    return value
