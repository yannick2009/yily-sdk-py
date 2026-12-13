"""Conversions from raw variable values to str, int, float, bool and timedelta.
Errors never expose the variable value.
"""

import datetime
import math
import re
from typing import Any, overload

from ._duration import DurationError, parse_duration
from ._errors import YilyError, YilyErrorCode

# The twelve literals the cross-language SDK contract defines for booleans:
# matching is case-sensitive and surrounding whitespace is never trimmed.
_TRUE_LITERALS = frozenset({"1", "t", "T", "true", "TRUE", "True"})
_FALSE_LITERALS = frozenset({"0", "f", "F", "false", "FALSE", "False"})

MIN_INT64 = -(2**63)
MAX_INT64 = 2**63 - 1
# 2**63 has 19 digits. Checking the length before int() keeps the conversion
# within CPython's 4300-digit limit, which would otherwise raise a ValueError.
_MAX_INT64_DIGITS = 19

# Explicit ASCII classes keep ``\d`` from accepting digits such as U+0661, and
# reject the whitespace, underscores and hex literals that int()/float() allow.
_INTEGER_PATTERN = re.compile(r"[+-]?[0-9]+")
_DECIMAL_FLOAT_PATTERN = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
)

# Non-finite literals, matched case-insensitively. Infinities carry an
# optional sign while NaN does not.
_SPECIAL_FLOATS: dict[str, float] = {
    "nan": math.nan,
    "inf": math.inf,
    "+inf": math.inf,
    "-inf": -math.inf,
    "infinity": math.inf,
    "+infinity": math.inf,
    "-infinity": -math.inf,
}


def to_str(raw: str) -> str:
    """Return the raw value unchanged, without trimming or transformation."""
    return raw


def to_int(raw: str, *, variable_name: str) -> int:
    """Convert a raw value to an :class:`int` within signed int64 bounds."""
    if _INTEGER_PATTERN.fullmatch(raw) is None:
        raise _invalid_value(variable_name, "int")
    # Converting the stripped digits, rather than the raw value, keeps int()
    # away from its limit however much zero padding the value carries.
    digits = (raw[1:] if raw[0] in "+-" else raw).lstrip("0")
    if len(digits) > _MAX_INT64_DIGITS:
        raise _invalid_value(variable_name, "int")
    value = -int(digits) if raw[0] == "-" and digits else int(digits or "0")
    if not MIN_INT64 <= value <= MAX_INT64:
        raise _invalid_value(variable_name, "int")
    return value


def to_float(raw: str, *, variable_name: str) -> float:
    """Convert a raw value to a :class:`float`."""
    if _DECIMAL_FLOAT_PATTERN.fullmatch(raw) is not None:
        value = float(raw)
        # A finite literal overflowing to infinity is out of range, while one
        # underflowing to zero is not: the contract treats it as zero.
        if not math.isfinite(value):
            raise _invalid_value(variable_name, "float")
        return value

    special = _SPECIAL_FLOATS.get(raw.lower())
    if special is None:
        raise _invalid_value(variable_name, "float")
    return special


def to_bool(raw: str, *, variable_name: str) -> bool:
    """Convert a raw value to a :class:`bool`."""
    if raw in _TRUE_LITERALS:
        return True
    if raw in _FALSE_LITERALS:
        return False
    raise _invalid_value(variable_name, "bool")


def to_timedelta(raw: str, *, variable_name: str) -> datetime.timedelta:
    """Convert a raw value to a timedelta, rejecting out-of-range and
    sub-microsecond values rather than rounding them."""
    try:
        return parse_duration(raw)
    except DurationError:
        # Suppress the context so the raw value cannot reach a traceback.
        raise _invalid_value(variable_name, "timedelta") from None


@overload
def convert(raw: str, target_type: type[str], *, variable_name: str) -> str: ...
@overload
def convert(raw: str, target_type: type[bool], *, variable_name: str) -> bool: ...
@overload
def convert(raw: str, target_type: type[int], *, variable_name: str) -> int: ...
@overload
def convert(raw: str, target_type: type[float], *, variable_name: str) -> float: ...
@overload
def convert(
    raw: str, target_type: type[datetime.timedelta], *, variable_name: str
) -> datetime.timedelta: ...


def convert(raw: str, target_type: type[Any], *, variable_name: str) -> Any:
    """Convert a raw value to ``target_type``, raising ``INVALID_VALUE`` or
    ``UNSUPPORTED_TYPE``."""
    # Types are compared by identity rather than with issubclass(), which would
    # route bool to to_int() since bool subclasses int in Python.
    if target_type is str:
        return to_str(raw)
    if target_type is bool:
        return to_bool(raw, variable_name=variable_name)
    if target_type is int:
        return to_int(raw, variable_name=variable_name)
    if target_type is float:
        return to_float(raw, variable_name=variable_name)
    if target_type is datetime.timedelta:
        return to_timedelta(raw, variable_name=variable_name)

    type_name = getattr(target_type, "__name__", "unknown")
    raise YilyError(
        YilyErrorCode.UNSUPPORTED_TYPE,
        f'yily: unsupported field type: "{type_name}" for variable "{variable_name}"',
    )


def _invalid_value(variable_name: str, type_name: str) -> YilyError:
    """Build an ``INVALID_VALUE`` error that never carries the value."""
    return YilyError(
        YilyErrorCode.INVALID_VALUE,
        f"yily: variable value has an invalid format: "
        f'variable "{variable_name}" is not a valid {type_name}',
    )
