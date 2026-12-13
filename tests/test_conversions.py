import datetime
import math
from typing import Any

import pytest

from yily._conversions import (
    MAX_INT64,
    MIN_INT64,
    convert,
    to_bool,
    to_float,
    to_int,
    to_str,
    to_timedelta,
)
from yily._errors import YilyError, YilyErrorCode

VARIABLE = "DATABASE_PASSWORD"


def assert_invalid_value(
    excinfo: pytest.ExceptionInfo[YilyError], type_name: str
) -> None:
    error = excinfo.value
    assert error.code is YilyErrorCode.INVALID_VALUE
    assert VARIABLE in error.message
    assert f"is not a valid {type_name}" in error.message


# --------------------------------------------------------------------------
# str
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    ["", "value", " padded ", "TRUE", "1.5", "multi\nline", "\t"],
)
def test_to_str_returns_the_raw_value(raw: str) -> None:
    assert to_str(raw) == raw


# --------------------------------------------------------------------------
# bool
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", True),
        ("t", True),
        ("T", True),
        ("true", True),
        ("TRUE", True),
        ("True", True),
        ("0", False),
        ("f", False),
        ("F", False),
        ("false", False),
        ("FALSE", False),
        ("False", False),
    ],
)
def test_to_bool_accepts_the_twelve_literals(raw: str, expected: bool) -> None:
    assert to_bool(raw, variable_name=VARIABLE) is expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "tRue",  # Matching is case-sensitive, not case-insensitive.
        "TrUe",
        "FaLsE",
        " true",  # Whitespace is never trimmed.
        "true ",
        "yes",
        "no",
        "on",
        "off",
        "y",
        "n",
        "2",
        "-1",
    ],
)
def test_to_bool_rejects_other_values(raw: str) -> None:
    with pytest.raises(YilyError) as excinfo:
        to_bool(raw, variable_name=VARIABLE)
    assert_invalid_value(excinfo, "bool")


# --------------------------------------------------------------------------
# int
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", 0),
        ("-0", 0),
        ("42", 42),
        ("+42", 42),
        ("-42", -42),
        ("007", 7),  # A leading zero stays decimal; it is not octal.
        ("9223372036854775807", MAX_INT64),
        ("-9223372036854775808", MIN_INT64),
    ],
)
def test_to_int_accepts_decimal_integers(raw: str, expected: int) -> None:
    assert to_int(raw, variable_name=VARIABLE) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "abc",
        "1.5",
        "1e3",
        "1_000",  # Accepted by int(), rejected here.
        "0x10",
        "0o10",
        "0b10",
        " 42",
        "42 ",
        "+-1",
        "--1",
        "4 2",
        "٤٢",  # Non-ASCII digits, which int() would accept.
        "9223372036854775808",  # One past the int64 maximum.
        "-9223372036854775809",  # One past the int64 minimum.
    ],
)
def test_to_int_rejects_other_values(raw: str) -> None:
    with pytest.raises(YilyError) as excinfo:
        to_int(raw, variable_name=VARIABLE)
    assert_invalid_value(excinfo, "int")


def test_to_int_handles_long_digit_runs() -> None:
    # CPython caps int() at 4300 digits, so padding is stripped and the
    # length is checked before converting.
    assert to_int("0" * 5000 + "1", variable_name=VARIABLE) == 1
    assert to_int("-" + "0" * 5000 + "42", variable_name=VARIABLE) == -42
    for raw in ["9" * 5000, "1" + "0" * 30]:
        with pytest.raises(YilyError) as excinfo:
            to_int(raw, variable_name=VARIABLE)
        assert_invalid_value(excinfo, "int")


# --------------------------------------------------------------------------
# float
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", 0.0),
        ("1.5", 1.5),
        ("+1.5", 1.5),
        ("-1.5", -1.5),
        (".5", 0.5),
        ("5.", 5.0),
        ("1e10", 1e10),
        ("1E-3", 1e-3),
        ("-2.5e+2", -250.0),
    ],
)
def test_to_float_accepts_decimal_literals(raw: str, expected: float) -> None:
    assert to_float(raw, variable_name=VARIABLE) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Inf", math.inf),
        ("inf", math.inf),
        ("INF", math.inf),
        ("+Inf", math.inf),
        ("-Inf", -math.inf),
        ("Infinity", math.inf),
        ("+Infinity", math.inf),
        ("-Infinity", -math.inf),
    ],
)
def test_to_float_accepts_infinities(raw: str, expected: float) -> None:
    assert to_float(raw, variable_name=VARIABLE) == expected


@pytest.mark.parametrize("raw", ["NaN", "nan", "NAN", "nAn"])
def test_to_float_accepts_unsigned_nan(raw: str) -> None:
    assert math.isnan(to_float(raw, variable_name=VARIABLE))


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "abc",
        "1_000.5",  # Accepted by float(), rejected here.
        "0x1p-2",  # Hexadecimal float.
        " 1.5",
        "1.5 ",
        "-NaN",  # NaN carries no sign.
        "+NaN",
        "infin",
        "1e999",  # Overflows to infinity, so it is out of range.
        "-1e999",
        "--1",
        ".",
        "1.2.3",
    ],
)
def test_to_float_rejects_other_values(raw: str) -> None:
    with pytest.raises(YilyError) as excinfo:
        to_float(raw, variable_name=VARIABLE)
    assert_invalid_value(excinfo, "float")


# --------------------------------------------------------------------------
# timedelta
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", datetime.timedelta(0)),
        ("5s", datetime.timedelta(seconds=5)),
        ("1h30m", datetime.timedelta(hours=1, minutes=30)),
        ("-250ms", datetime.timedelta(milliseconds=-250)),
        ("1us", datetime.timedelta(microseconds=1)),
    ],
)
def test_to_timedelta_accepts_valid_durations(
    raw: str, expected: datetime.timedelta
) -> None:
    assert to_timedelta(raw, variable_name=VARIABLE) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "5", "abc", "1 s", "1ns", "1.5ns", "1.5us", "9223372036854775808ns"],
)
def test_to_timedelta_rejects_invalid_durations(raw: str) -> None:
    with pytest.raises(YilyError) as excinfo:
        to_timedelta(raw, variable_name=VARIABLE)
    assert_invalid_value(excinfo, "timedelta")


def test_to_timedelta_suppresses_the_parser_error_context() -> None:
    # Suppressed context keeps the parser error out of rendered tracebacks.
    with pytest.raises(YilyError) as excinfo:
        to_timedelta("S3CR3T", variable_name=VARIABLE)
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__suppress_context__ is True


# --------------------------------------------------------------------------
# convert
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "target_type", "expected"),
    [
        ("value", str, "value"),
        ("42", int, 42),
        ("1.5", float, 1.5),
        ("true", bool, True),
        ("1h30m", datetime.timedelta, datetime.timedelta(minutes=90)),
    ],
)
def test_convert_dispatches_on_the_target_type(
    raw: str, target_type: type[Any], expected: object
) -> None:
    assert convert(raw, target_type, variable_name=VARIABLE) == expected


def test_convert_distinguishes_bool_from_int() -> None:
    # bool subclasses int, so dispatch must not collapse the two.
    assert convert("1", bool, variable_name=VARIABLE) is True
    assert convert("1", int, variable_name=VARIABLE) == 1
    assert type(convert("1", int, variable_name=VARIABLE)) is int

    # Values legal for one type stay illegal for the other.
    with pytest.raises(YilyError):
        convert("42", bool, variable_name=VARIABLE)
    with pytest.raises(YilyError):
        convert("true", int, variable_name=VARIABLE)


@pytest.mark.parametrize("target_type", [list, dict, bytes, complex, datetime.date])
def test_convert_rejects_unsupported_types(target_type: type[Any]) -> None:
    with pytest.raises(YilyError) as excinfo:
        convert("value", target_type, variable_name=VARIABLE)
    error = excinfo.value
    assert error.code is YilyErrorCode.UNSUPPORTED_TYPE
    assert VARIABLE in error.message
    assert target_type.__name__ in error.message


# --------------------------------------------------------------------------
# Secret safety
# --------------------------------------------------------------------------


@pytest.mark.parametrize("target_type", [int, float, bool, datetime.timedelta])
def test_conversion_errors_never_expose_the_value(target_type: type[Any]) -> None:
    secret = "sk-live-9f3a1c7e-SUPER-SECRET"
    with pytest.raises(YilyError) as excinfo:
        convert(secret, target_type, variable_name=VARIABLE)
    error = excinfo.value
    assert secret not in error.message
    assert secret not in str(error)
    assert secret not in repr(error)
