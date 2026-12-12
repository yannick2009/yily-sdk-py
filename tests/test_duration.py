import datetime

import pytest

from yily._duration import (
    MAX_INT64_NANOSECONDS,
    parse_duration,
    parse_duration_nanoseconds,
)

MICROSECOND_NS = 1_000
# Largest and smallest int64 nanosecond values that land on the microsecond
# grid, so range checks can be tested independently of representability.
MAX_REPRESENTABLE_NS = (MAX_INT64_NANOSECONDS // MICROSECOND_NS) * MICROSECOND_NS
MIN_REPRESENTABLE_NS = -MAX_REPRESENTABLE_NS


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Bare zero, the only duration accepted without a unit.
        ("0", datetime.timedelta(0)),
        ("+0", datetime.timedelta(0)),
        ("-0", datetime.timedelta(0)),
        ("0s", datetime.timedelta(0)),
        # Single components.
        ("5s", datetime.timedelta(seconds=5)),
        ("250ms", datetime.timedelta(milliseconds=250)),
        ("1m", datetime.timedelta(minutes=1)),
        ("+5s", datetime.timedelta(seconds=5)),
        ("-5s", datetime.timedelta(seconds=-5)),
        # Fractions, including an empty fractional part.
        ("1.5h", datetime.timedelta(hours=1, minutes=30)),
        (".5s", datetime.timedelta(milliseconds=500)),
        ("5.s", datetime.timedelta(seconds=5)),
        # Multiple components are summed, in any order, with no uniqueness
        # constraint.
        ("1h30m", datetime.timedelta(hours=1, minutes=30)),
        ("1h1m1s", datetime.timedelta(seconds=3661)),
        ("1h30m15.5s", datetime.timedelta(seconds=5415.5)),
        ("30m1h", datetime.timedelta(hours=1, minutes=30)),
        ("1s1s", datetime.timedelta(seconds=2)),
        ("-1h30m", datetime.timedelta(hours=-1, minutes=-30)),
        # All three microsecond spellings are equivalent.
        ("1us", datetime.timedelta(microseconds=1)),
        ("1µs", datetime.timedelta(microseconds=1)),  # U+00B5 micro sign
        ("1μs", datetime.timedelta(microseconds=1)),  # U+03BC Greek mu
        # Nanoseconds are accepted when they land on the microsecond grid.
        ("1000ns", datetime.timedelta(microseconds=1)),
        ("1500000ns", datetime.timedelta(milliseconds=1.5)),
        ("0.000002s", datetime.timedelta(microseconds=2)),
    ],
)
def test_parse_valid_durations(raw: str, expected: datetime.timedelta) -> None:
    assert parse_duration(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "+",
        "-",
        "5",  # Missing unit.
        "1h30",  # Missing unit on the trailing component.
        "abc",
        "1x",  # Unknown unit.
        "1d",  # Days are not part of the grammar.
        "1S",  # Units are case-sensitive.
        "1H",
        "1 s",  # Whitespace is never trimmed or skipped.
        " 1s",
        "1s ",
        "--1s",
        "+-1s",
        "1s-2s",  # A sign is only allowed at the very start.
        "1..5s",
        "1.",
        ".s",
        "00",  # The zero special case is an exact match.
        "1e3s",  # Exponents are not part of the grammar.
        "1_000ns",
    ],
)
def test_parse_rejects_malformed_durations(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_duration(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "1ns",
        "999ns",
        "1500ns",
        "1.5ns",
        # Documented in docs/sdk-contract.md: 1.5 microseconds cannot be held
        # by timedelta, which has microsecond resolution.
        "1.5us",
        "1.5µs",  # U+00B5 micro sign
        "1.5μs",  # U+03BC Greek mu
        "0.0000001s",  # 100ns.
        "0.0015ms",  # 1500ns.
        "-1ns",
        "1s1ns",  # A representable component does not excuse the sum.
    ],
)
def test_parse_rejects_sub_microsecond_durations(raw: str) -> None:
    # The grammar itself accepts these values; only the conversion to
    # timedelta rejects them, with no silent rounding.
    assert parse_duration_nanoseconds(raw) % MICROSECOND_NS != 0
    with pytest.raises(ValueError):
        parse_duration(raw)


@pytest.mark.parametrize(
    ("raw", "expected_nanoseconds"),
    [
        ("9223372036854775807ns", MAX_INT64_NANOSECONDS),
        ("-9223372036854775808ns", -(2**63)),
        ("9223372036854775us", 9_223_372_036_854_775_000),
    ],
)
def test_int64_bounds_are_inclusive(raw: str, expected_nanoseconds: int) -> None:
    assert parse_duration_nanoseconds(raw) == expected_nanoseconds


@pytest.mark.parametrize(
    "raw",
    [
        "9223372036854775808ns",  # One nanosecond past the int64 maximum.
        "-9223372036854775809ns",  # One nanosecond past the int64 minimum.
        "9223372036854776us",
        "3000000h",  # Rejected by the per-component overflow guard.
        "9223372036854775807ns9223372036854775807ns",  # Rejected by the sum.
        "10000000000000000000000000000000ns",
    ],
)
def test_parse_rejects_out_of_range_durations(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_duration_nanoseconds(raw)


def test_representable_int64_extremes_round_trip() -> None:
    assert parse_duration(f"{MAX_REPRESENTABLE_NS}ns") == datetime.timedelta(
        microseconds=MAX_REPRESENTABLE_NS // MICROSECOND_NS
    )
    assert parse_duration(f"{MIN_REPRESENTABLE_NS}ns") == datetime.timedelta(
        microseconds=MIN_REPRESENTABLE_NS // MICROSECOND_NS
    )


def test_negative_sign_applies_to_every_component() -> None:
    assert parse_duration_nanoseconds("-1h1s") == -(3600 * 10**9 + 10**9)


@pytest.mark.parametrize(
    "raw",
    ["S3CR3T-DATABASE-PASSWORD", "1.5ns", "9223372036854776us", "1 s"],
)
def test_errors_never_expose_the_value(raw: str) -> None:
    with pytest.raises(ValueError) as excinfo:
        parse_duration(raw)
    assert raw not in str(excinfo.value)
