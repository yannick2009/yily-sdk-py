import math
from datetime import timedelta

import pytest

from yily import YilyError, YilyErrorCode
from yily._convert import (
    INT64_MAX,
    INT64_MIN,
    convert_value,
    parse_bool,
    parse_duration,
    parse_float,
    parse_int,
)


class TestStringConversion:
    @pytest.mark.parametrize("raw", ["", "hello", "  padded  ", "123", "line1\nline2"])
    def test_valid_strings(self, raw: str) -> None:
        assert convert_value(raw, str, variable_name="APP_NAME") == raw


class TestIntConversion:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("0", 0),
            ("+0", 0),
            ("-0", 0),
            ("42", 42),
            ("+42", 42),
            ("-42", -42),
            ("007", 7),
            ("0" * 5000 + "1", 1),
            ("-" + "0" * 5000 + "1", -1),
            (str(INT64_MAX), INT64_MAX),
            (str(INT64_MIN), INT64_MIN),
        ],
    )
    def test_valid_ints(self, raw: str, expected: int) -> None:
        assert parse_int(raw) == expected
        assert convert_value(raw, int, variable_name="PORT") == expected
        assert type(convert_value(raw, int)) is int

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            " ",
            " 42",
            "42 ",
            "42\n",
            "1_000",
            "1.0",
            "1e2",
            "0x10",
            "+",
            "-",
            "abc",
            "٢٣",  # non-ASCII Arabic-Indic digits
            str(INT64_MAX + 1),
            str(INT64_MIN - 1),
            "9" * 5000,
            "-" + "9" * 5000,
        ],
    )
    def test_invalid_ints(self, raw: str) -> None:
        with pytest.raises(YilyError) as exc_info:
            convert_value(raw, int, variable_name="DB_PORT")
        assert exc_info.value.code is YilyErrorCode.INVALID_VALUE
        assert "DB_PORT" in exc_info.value.message
        assert "int" in exc_info.value.message
        if raw.strip():
            assert raw not in exc_info.value.message


class TestFloatConversion:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("0", 0.0),
            ("-0", -0.0),
            ("3.14", 3.14),
            ("+3.14", 3.14),
            ("-3.14", -3.14),
            (".5", 0.5),
            ("5.", 5.0),
            ("1e10", 1e10),
            ("1E-5", 1e-5),
            ("2.5e+3", 2500.0),
            ("1e-400", 0.0),  # underflow to zero is accepted
            ("-1e-400", -0.0),
        ],
    )
    def test_valid_finite_floats(self, raw: str, expected: float) -> None:
        result = parse_float(raw)
        assert result == expected
        assert convert_value(raw, float, variable_name="RATE") == expected

    @pytest.mark.parametrize("raw", ["nan", "NaN", "NAN"])
    def test_valid_nan(self, raw: str) -> None:
        assert math.isnan(parse_float(raw))
        assert math.isnan(convert_value(raw, float))

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("inf", math.inf),
            ("+inf", math.inf),
            ("INF", math.inf),
            ("infinity", math.inf),
            ("+Infinity", math.inf),
            ("-inf", -math.inf),
            ("-INF", -math.inf),
            ("-infinity", -math.inf),
            ("-INFINITY", -math.inf),
        ],
    )
    def test_valid_infinity(self, raw: str, expected: float) -> None:
        assert parse_float(raw) == expected
        assert convert_value(raw, float) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            " ",
            " 1.5",
            "1.5 ",
            "1.5\n",
            "1_000.5",
            ".",
            "+.",
            "1e",
            "1e+",
            "0x1.fp3",
            "+nan",
            "-nan",
            "1e400",  # overflow to +inf is rejected
            "-1e400",  # overflow to -inf is rejected
            "1e309",
            "1" + "0" * 5000,
            "abc",
        ],
    )
    def test_invalid_floats(self, raw: str) -> None:
        with pytest.raises(YilyError) as exc_info:
            convert_value(raw, float, variable_name="RATIO")
        assert exc_info.value.code is YilyErrorCode.INVALID_VALUE
        assert "RATIO" in exc_info.value.message
        assert "float" in exc_info.value.message
        if raw.strip():
            assert raw not in exc_info.value.message


class TestBoolConversion:
    @pytest.mark.parametrize("raw", ["1", "t", "T", "TRUE", "true", "True"])
    def test_valid_true_values(self, raw: str) -> None:
        assert parse_bool(raw) is True
        assert convert_value(raw, bool, variable_name="DEBUG") is True

    @pytest.mark.parametrize("raw", ["0", "f", "F", "FALSE", "false", "False"])
    def test_valid_false_values(self, raw: str) -> None:
        assert parse_bool(raw) is False
        assert convert_value(raw, bool, variable_name="DEBUG") is False

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "yes",
            "no",
            "on",
            "off",
            "2",
            "-1",
            " true",
            "true ",
            "true\n",
            "tRuE",
            "fAlSe",
        ],
    )
    def test_invalid_bools(self, raw: str) -> None:
        with pytest.raises(YilyError) as exc_info:
            convert_value(raw, bool, variable_name="FEATURE_FLAG")
        assert exc_info.value.code is YilyErrorCode.INVALID_VALUE
        assert "FEATURE_FLAG" in exc_info.value.message
        assert "bool" in exc_info.value.message
        if raw.strip():
            assert raw not in exc_info.value.message


class TestDurationConversion:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("0", timedelta(0)),
            ("+0", timedelta(0)),
            ("-0", timedelta(0)),
            ("0s", timedelta(0)),
            ("0ns", timedelta(0)),
            ("1000ns", timedelta(microseconds=1)),
            ("500ns500ns", timedelta(microseconds=1)),
            ("1us", timedelta(microseconds=1)),
            ("1\u00b5s", timedelta(microseconds=1)),  # micro sign µs
            ("1\u03bcs", timedelta(microseconds=1)),  # Greek mu μs
            ("0.5us0.5us", timedelta(microseconds=1)),
            ("0.5us0.25us0.25us", timedelta(microseconds=1)),
            ("-0.5us0.5us", timedelta(microseconds=-1)),
            ("0.0005ms0.0005ms", timedelta(microseconds=1)),
            ("0.0000004s0.0000006s", timedelta(microseconds=1)),
            ("0.00000000025h100ns", timedelta(microseconds=1)),
            ("0.000000000125h0.000000000125h100ns", timedelta(microseconds=1)),
            ("0.5ns" * 2000, timedelta(microseconds=1)),
            ("1ms", timedelta(milliseconds=1)),
            ("1.5ms", timedelta(microseconds=1500)),
            ("0.001ms", timedelta(microseconds=1)),
            ("1s", timedelta(seconds=1)),
            ("1.s", timedelta(seconds=1)),
            ("0" * 5000 + "1s", timedelta(seconds=1)),
            ("+1s", timedelta(seconds=1)),
            ("-1s", timedelta(seconds=-1)),
            ("1.5s", timedelta(seconds=1, milliseconds=500)),
            (".5s", timedelta(milliseconds=500)),
            ("5.s", timedelta(seconds=5)),
            ("1m30s", timedelta(minutes=1, seconds=30)),
            ("1h30m45s", timedelta(hours=1, minutes=30, seconds=45)),
            ("-2h45m", timedelta(hours=-2, minutes=-45)),
            ("1.5h", timedelta(hours=1, minutes=30)),
            ("2h0.5m", timedelta(hours=2, seconds=30)),
            ("9223372036854775us", timedelta(microseconds=9_223_372_036_854_775)),
            ("-9223372036854775us", timedelta(microseconds=-9_223_372_036_854_775)),
        ],
    )
    def test_valid_durations(self, raw: str, expected: timedelta) -> None:
        assert parse_duration(raw) == expected
        assert convert_value(raw, timedelta, variable_name="TIMEOUT") == expected

    @pytest.mark.parametrize(
        "raw",
        [
            # Sub-microsecond values (no silent rounding)
            "1ns",
            "-1ns",
            "999ns",
            "1001ns",
            "1.5ns",
            "1.5us",
            "1.5\u00b5s",
            "1.5\u03bcs",
            "0.0005ms",
            "0.0000001s",
            "1s1ns",
            # Int64 nanosecond bounds exceeded or not divisible by 1000
            "9223372036854775807ns",  # INT64_MAX: not divisible by 1000
            "-9223372036854775808ns",  # INT64_MIN: not divisible by 1000
            "9223372036854776us",  # exceeds INT64_MAX
            "-9223372036854776us",  # below INT64_MIN
            "3000000h",  # exceeds INT64_MAX
            "-3000000h",  # below INT64_MIN
            # Malformed grammar
            "",
            "+",
            "-",
            "1",
            "1d",
            "1w",
            "1y",
            "s",
            ".s",
            "1s ",
            " 1s",
            "1s\n",
            "1s-2s",
            "1s+2s",
            "1.2.3s",
            "1s2",
            "1sm",
            "1ss",
            "1..5s",
            "1s1.",
            "9" * 5000 + "s",
            "0." + "1" * 4000 + "s",
            "0." + "1" * 5000 + "s",
            "0." + "1" * 50000 + "s",
            "abc",
        ],
    )
    def test_invalid_durations(self, raw: str) -> None:
        with pytest.raises(YilyError) as exc_info:
            convert_value(raw, timedelta, variable_name="REQUEST_TIMEOUT")
        assert exc_info.value.code is YilyErrorCode.INVALID_VALUE
        assert exc_info.value.message == (
            'yily: variable "REQUEST_TIMEOUT" has an invalid value '
            "for target type timedelta"
        )


class TestErrorSecurityAndUnsupportedTypes:
    def test_secret_value_is_never_leaked_in_conversion_error(self) -> None:
        secret = "super_secret_token_value_12345"
        for target_type in (int, float, bool, timedelta):
            with pytest.raises(YilyError) as exc_info:
                convert_value(secret, target_type, variable_name="API_SECRET")
            assert exc_info.value.code is YilyErrorCode.INVALID_VALUE
            assert "API_SECRET" in exc_info.value.message
            assert secret not in exc_info.value.message

    def test_unsupported_type_raises_unsupported_type(self) -> None:
        with pytest.raises(YilyError) as exc_info:
            convert_value("secret_payload", bytes, variable_name="RAW_BYTES")
        assert exc_info.value.code is YilyErrorCode.UNSUPPORTED_TYPE
        assert "RAW_BYTES" in exc_info.value.message
        assert "bytes" in exc_info.value.message
        assert "secret_payload" not in exc_info.value.message
