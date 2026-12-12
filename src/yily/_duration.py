"""Strict parsing of the duration grammar ``[-+]?([0-9]*(\\.[0-9]*)?[a-z]+)+``.
Errors are value-free: callers translate them into ``INVALID_VALUE``.
"""

import datetime
import re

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

# Explicit ASCII classes: ``\d`` and ``str.isdigit()`` would also match
# digits such as U+0661, which the grammar rejects.
_NUMBER_PATTERN = re.compile(r"[0-9]+(?:\.[0-9]*)?|\.[0-9]+")
_ASCII_DIGITS = frozenset("0123456789")


def parse_duration(raw: str) -> datetime.timedelta:
    """Parse a duration into a timedelta, raising ValueError on a sub-microsecond
    remainder rather than rounding."""
    nanoseconds = parse_duration_nanoseconds(raw)
    if nanoseconds % NANOSECONDS_PER_MICROSECOND:
        raise ValueError("duration is not representable at microsecond precision")
    return datetime.timedelta(microseconds=nanoseconds // NANOSECONDS_PER_MICROSECOND)


def parse_duration_nanoseconds(raw: str) -> int:
    """Parse a duration into signed int64 nanoseconds, raising ValueError on a
    grammar violation or an out-of-range value."""
    value = raw
    negative = False

    if value and value[0] in "+-":
        negative = value[0] == "-"
        value = value[1:]

    # Special case: once the sign is consumed, a bare "0" is the only
    # duration accepted without a unit.
    if value == "0":
        return 0
    if not value:
        raise ValueError("invalid duration")

    total = 0
    while value:
        number, value = _consume_number(value)
        unit_text, value = _consume_unit(value)
        unit = _UNIT_NANOSECONDS.get(unit_text)
        if unit is None:
            raise ValueError("unknown unit in duration")
        total += _component_nanoseconds(number, unit)
        if total > _MAX_MAGNITUDE_NANOSECONDS:
            raise ValueError("invalid duration")

    if negative:
        return -total
    if total > MAX_INT64_NANOSECONDS:
        raise ValueError("invalid duration")
    return total


def _consume_number(value: str) -> tuple[str, str]:
    """Split the leading ``[0-9]*(\\.[0-9]*)?`` number from ``value``."""
    match = _NUMBER_PATTERN.match(value)
    if match is None:
        raise ValueError("invalid duration")
    return match.group(), value[match.end() :]


def _consume_unit(value: str) -> tuple[str, str]:
    """Split the leading unit, which runs until the next digit or decimal point,
    so a malformed number such as ``"1..5s"`` yields an empty unit."""
    index = 0
    while (
        index < len(value) and value[index] != "." and value[index] not in _ASCII_DIGITS
    ):
        index += 1
    if index == 0:
        raise ValueError("missing unit in duration")
    return value[:index], value[index:]


def _component_nanoseconds(number: str, unit: int) -> int:
    """Convert one ``<number><unit>`` component to nanoseconds, the fractional
    part being evaluated exactly and truncated toward zero."""
    integer_text, _, fraction_text = number.partition(".")
    integer_part = int(integer_text) if integer_text else 0
    if integer_part > _MAX_MAGNITUDE_NANOSECONDS // unit:
        raise ValueError("invalid duration")

    component = integer_part * unit
    if fraction_text:
        component += int(fraction_text) * unit // 10 ** len(fraction_text)
    if component > _MAX_MAGNITUDE_NANOSECONDS:
        raise ValueError("invalid duration")
    return component
