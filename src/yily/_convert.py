"""Native value conversions and strict duration parsing."""

from __future__ import annotations

import math
import re
from datetime import timedelta
from typing import overload

from yily._errors import YilyError, YilyErrorCode

INT64_MIN = -(1 << 63)
INT64_MAX = (1 << 63) - 1
_MAX_UNSIGNED_INT64_MAGNITUDE = 1 << 63
_MAX_INT64_DIGITS = 19  # len(str(1 << 63)) == 19
_NANOSECONDS_PER_MICROSECOND = 1_000
_SUB_NS_BLOCK_DIGITS = 9
_SUB_NS_BLOCK_BASE = 10**_SUB_NS_BLOCK_DIGITS

_INTEGER_PATTERN = re.compile(r"^[+-]?\d+\Z", re.ASCII)
_DECIMAL_FLOAT_PATTERN = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z",
    re.ASCII,
)
_DURATION_NUMBER_PATTERN = re.compile(r"^(?:\d+(?:\.\d*)?|\.\d+)", re.ASCII)

_TRUE_VALUES = frozenset({"1", "t", "T", "TRUE", "true", "True"})
_FALSE_VALUES = frozenset({"0", "f", "F", "FALSE", "false", "False"})

# Each unit expressed as (total_ns, decimal_scale, multiplier) where
# total_ns == multiplier * 10**decimal_scale.
_UNIT_SPEC: dict[str, tuple[int, int, int]] = {
    "ns": (1, 0, 1),
    "us": (1_000, 3, 1),
    "\u00b5s": (1_000, 3, 1),  # micro sign (µs)
    "\u03bcs": (1_000, 3, 1),  # Greek small letter mu (μs)
    "ms": (1_000_000, 6, 1),
    "s": (1_000_000_000, 9, 1),
    "m": (60 * 1_000_000_000, 10, 6),
    "h": (3_600 * 1_000_000_000, 11, 36),
}


def _invalid_value(type_name: str, variable_name: str | None) -> YilyError:
    if variable_name:
        message = (
            f'yily: variable "{variable_name}" has an invalid value '
            f"for target type {type_name}"
        )
    else:
        message = (
            f"yily: variable value has an invalid format for target type {type_name}"
        )
    return YilyError(YilyErrorCode.INVALID_VALUE, message)


def parse_int(raw: str, *, variable_name: str | None = None) -> int:
    """Parse a strict signed decimal integer within signed 64-bit bounds."""
    if _INTEGER_PATTERN.fullmatch(raw) is None:
        raise _invalid_value("int", variable_name)

    negative = raw.startswith("-")
    digits = raw[1:] if raw[0] in "+-" else raw
    digits = digits.lstrip("0") or "0"
    if len(digits) > _MAX_INT64_DIGITS:
        raise _invalid_value("int", variable_name)

    value = -int(digits) if negative else int(digits)
    if value < INT64_MIN or value > INT64_MAX:
        raise _invalid_value("int", variable_name)
    return value


def parse_float(raw: str, *, variable_name: str | None = None) -> float:
    """Parse a float matching Go/JS decimal, exponent, NaN, and Infinity forms."""
    if _DECIMAL_FLOAT_PATTERN.fullmatch(raw) is not None:
        value = float(raw)
        if not math.isfinite(value):
            raise _invalid_value("float", variable_name)
        return value

    lowered = raw.lower()
    if lowered == "nan":
        return math.nan
    if lowered in {"inf", "+inf", "infinity", "+infinity"}:
        return math.inf
    if lowered in {"-inf", "-infinity"}:
        return -math.inf

    raise _invalid_value("float", variable_name)


def parse_bool(raw: str, *, variable_name: str | None = None) -> bool:
    """Parse a boolean matching Go's strconv.ParseBool and JS SDK semantics."""
    if raw in _TRUE_VALUES:
        return True
    if raw in _FALSE_VALUES:
        return False
    raise _invalid_value("bool", variable_name)


def parse_duration(raw: str, *, variable_name: str | None = None) -> timedelta:
    """Parse a Go/JS duration string into a timedelta with exact microsecond precision.
    Enforces signed int64 nanosecond bounds and rejects any duration that cannot
    be represented exactly as an integer number of microseconds (no silent rounding).
    """
    value = raw
    negative = False

    if value.startswith("-"):
        negative = True
        value = value[1:]
    elif value.startswith("+"):
        value = value[1:]

    if value == "0":
        return timedelta(0)
    if value == "":
        raise _invalid_value("timedelta", variable_name)

    total_ns = 0
    sub_ns_terms: list[tuple[str, int]] = []

    while value:
        match = _DURATION_NUMBER_PATTERN.match(value)
        if match is None:
            raise _invalid_value("timedelta", variable_name)

        number_text = match.group(0)
        value = value[len(number_text) :]

        unit_end = 0
        while unit_end < len(value):
            ch = value[unit_end]
            if ch == "." or ("0" <= ch <= "9"):
                break
            unit_end += 1

        if unit_end == 0:
            raise _invalid_value("timedelta", variable_name)

        unit_text = value[:unit_end]
        value = value[unit_end:]

        unit_spec = _UNIT_SPEC.get(unit_text)
        if unit_spec is None:
            raise _invalid_value("timedelta", variable_name)

        unit_ns, scale, multiplier = unit_spec
        integer_part, fraction_text = _split_duration_component(
            number_text, unit_ns, variable_name
        )

        component_ns = integer_part * unit_ns
        if fraction_text:
            head = fraction_text[:scale]
            if head:
                head_digits = head.ljust(scale, "0")
                component_ns += int(head_digits) * multiplier
            tail = fraction_text[scale:]
            if tail:
                sub_ns_terms.append((tail, multiplier))

        total_ns += component_ns
        if total_ns > _MAX_UNSIGNED_INT64_MAGNITUDE:
            raise _invalid_value("timedelta", variable_name)

    if sub_ns_terms:
        total_ns += _sum_sub_nanoseconds(sub_ns_terms, variable_name)
        if total_ns > _MAX_UNSIGNED_INT64_MAGNITUDE:
            raise _invalid_value("timedelta", variable_name)

    signed_ns = -total_ns if negative else total_ns
    if signed_ns < INT64_MIN or signed_ns > INT64_MAX:
        raise _invalid_value("timedelta", variable_name)

    if signed_ns % _NANOSECONDS_PER_MICROSECOND != 0:
        raise _invalid_value("timedelta", variable_name)

    return timedelta(microseconds=signed_ns // _NANOSECONDS_PER_MICROSECOND)


def _sum_sub_nanoseconds(
    terms: list[tuple[str, int]],
    variable_name: str | None,
) -> int:
    """Sum sub-nanosecond decimal tails exactly in base 10^9.

    Returns the exact integer nanosecond carry if all sub-nanosecond digits
    cancel out; otherwise raises INVALID_VALUE immediately.
    """
    max_len = max(len(tail) for tail, _ in terms)
    padded_len = (
        (max_len + _SUB_NS_BLOCK_DIGITS - 1) // _SUB_NS_BLOCK_DIGITS
    ) * _SUB_NS_BLOCK_DIGITS

    carry = 0
    for pos in range(padded_len - _SUB_NS_BLOCK_DIGITS, -1, -_SUB_NS_BLOCK_DIGITS):
        block_sum = carry
        for tail, multiplier in terms:
            if pos < len(tail):
                chunk = tail[pos : pos + _SUB_NS_BLOCK_DIGITS]
                if len(chunk) < _SUB_NS_BLOCK_DIGITS:
                    chunk = chunk.ljust(_SUB_NS_BLOCK_DIGITS, "0")
                block_sum += int(chunk) * multiplier

        if block_sum % _SUB_NS_BLOCK_BASE != 0:
            raise _invalid_value("timedelta", variable_name)
        carry = block_sum // _SUB_NS_BLOCK_BASE

    return carry


def _split_duration_component(
    number_text: str,
    unit_ns: int,
    variable_name: str | None,
) -> tuple[int, str]:
    dot_index = number_text.find(".")
    if dot_index == -1:
        integer_text = number_text
        fraction_text = ""
    else:
        integer_text = number_text[:dot_index]
        fraction_text = number_text[dot_index + 1 :].rstrip("0")

    integer_digits = integer_text.lstrip("0")
    if len(integer_digits) > _MAX_INT64_DIGITS:
        raise _invalid_value("timedelta", variable_name)

    integer_part = int(integer_digits) if integer_digits else 0
    if integer_part > _MAX_UNSIGNED_INT64_MAGNITUDE // unit_ns:
        raise _invalid_value("timedelta", variable_name)

    return integer_part, fraction_text


@overload
def convert_value(
    raw: str,
    target_type: type[str],
    *,
    variable_name: str | None = None,
) -> str: ...


@overload
def convert_value(
    raw: str,
    target_type: type[bool],
    *,
    variable_name: str | None = None,
) -> bool: ...


@overload
def convert_value(
    raw: str,
    target_type: type[int],
    *,
    variable_name: str | None = None,
) -> int: ...


@overload
def convert_value(
    raw: str,
    target_type: type[float],
    *,
    variable_name: str | None = None,
) -> float: ...


@overload
def convert_value(
    raw: str,
    target_type: type[timedelta],
    *,
    variable_name: str | None = None,
) -> timedelta: ...


@overload
def convert_value(
    raw: str,
    target_type: type[object],
    *,
    variable_name: str | None = None,
) -> object: ...


def convert_value(
    raw: str,
    target_type: type[object],
    *,
    variable_name: str | None = None,
) -> object:
    """Convert a raw Yily string value to a supported native Python type."""
    if target_type is str:
        return raw
    if target_type is bool:
        return parse_bool(raw, variable_name=variable_name)
    if target_type is int:
        return parse_int(raw, variable_name=variable_name)
    if target_type is float:
        return parse_float(raw, variable_name=variable_name)
    if target_type is timedelta:
        return parse_duration(raw, variable_name=variable_name)

    type_name = getattr(target_type, "__name__", str(target_type))
    if variable_name:
        message = (
            f'yily: unsupported target type {type_name} for variable "{variable_name}"'
        )
    else:
        message = f"yily: unsupported target type {type_name}"
    raise YilyError(YilyErrorCode.UNSUPPORTED_TYPE, message)
