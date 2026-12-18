"""Tests for URL, variable name, and endpoint normalization utilities."""

import pytest

from yily import YilyError, YilyErrorCode
from yily._utils import (
    build_endpoint,
    normalize_base_url,
    normalize_variable_name,
)


class TestNormalizeVariableName:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("db_host", "DB_HOST"),
            ("DB_HOST", "DB_HOST"),
            ("DB HOST", "DB_HOST"),
            (" db   host ", "DB_HOST"),
            ("\tdb\n\r host\v\f", "DB_HOST"),
            ("db\u00a0host", "DB_HOST"),
            ("a", "A"),
            ("A1_B2", "A1_B2"),
            ("a" * 255, "A" * 255),
        ],
    )
    def test_valid_names(self, raw: str, expected: str) -> None:
        normalized = normalize_variable_name(raw)
        assert normalized == expected
        # Normalization is idempotent.
        assert normalize_variable_name(normalized) == normalized

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   ",
            "DB-HOST",
            "DB.HOST",
            "../SECRET",
            "DB/HOST",
            "DB:HOST",
            "a" * 256,
            "café",
            "DB_HÔST",
            "ß",
            None,
            123,
        ],
    )
    def test_invalid_names(self, raw: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            normalize_variable_name(raw)
        assert exc_info.value.code is YilyErrorCode.INVALID_VARIABLE_NAME


class TestNormalizeBaseURL:
    @pytest.mark.parametrize(
        ("raw", "allow_insecure_http", "expected"),
        [
            ("https://yily.example.com", False, "https://yily.example.com"),
            ("HTTPS://YILY.EXAMPLE.COM/", False, "https://yily.example.com"),
            (
                "https://Yily.Example.Com:8443/yily/",
                False,
                "https://yily.example.com:8443/yily",
            ),
            (
                "https://yily.example.com:080",
                False,
                "https://yily.example.com:80",
            ),
            ("https://yily.example.com/a/b/c", False, "https://yily.example.com/a/b/c"),
            ("http://127.0.0.1:8080", False, "http://127.0.0.1:8080"),
            ("http://127.0.0.1:8080/", False, "http://127.0.0.1:8080"),
            ("http://127.12.34.56/yily/", False, "http://127.12.34.56/yily"),
            ("http://[::1]:8080/", False, "http://[::1]:8080"),
            ("http://[::1]/base", False, "http://[::1]/base"),
            ("HTTP://YILY.INTERNAL:8080/api/", True, "http://yily.internal:8080/api"),
            ("http://localhost:8080", True, "http://localhost:8080"),
        ],
    )
    def test_valid_and_idempotent_base_urls(
        self,
        raw: str,
        allow_insecure_http: bool,
        expected: str,
    ) -> None:
        result = normalize_base_url(raw, allow_insecure_http=allow_insecure_http)
        assert result == expected
        assert (
            normalize_base_url(result, allow_insecure_http=allow_insecure_http)
            == result
        )

    @pytest.mark.parametrize("raw", ["", None])
    def test_missing_base_url(self, raw: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            normalize_base_url(raw)
        assert exc_info.value.code is YilyErrorCode.MISSING_BASE_URL

    @pytest.mark.parametrize(
        "raw",
        [
            "http://yily.example.com",
            "http://localhost:8080",
            "http://192.168.1.10:8080",
            "http://[::ffff:127.0.0.1]:8080",
            "http://[::ffff:7f00:1]:8080",
        ],
    )
    def test_insecure_http_rejected_without_opt_in(self, raw: str) -> None:
        with pytest.raises(YilyError) as exc_info:
            normalize_base_url(raw, allow_insecure_http=False)
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL

    @pytest.mark.parametrize(
        "raw",
        [
            123,
            "   ",
            " https://yily.example.com",
            "https://yily.example.com ",
            "https://yily.example.com/my path",
            "https://yily.example.com\n",
            "https://yily.example.com\x00",
            "https://yily.example.com\x7f",
            "https://yily.example.com\\path",
            "ftp://yily.example.com",
            "/relative/path",
            "https://",
            "https:///path",
            "https://user:pass@yily.example.com",
            "https://@yily.example.com",
            "https://yily.example.com?foo=bar",
            "https://yily.example.com?",
            "https://yily.example.com#frag",
            "https://yily.example.com#",
            "https://yily.example.com:",
            "https://yily.example.com:0",
            "https://yily.example.com:65536",
            "https://yily.example.com:abc",
            "https://[::1/",
            "https://[invalid]",
            "https://127.1",
            "https://0x7f.1",
            "https://yily.example.com.",
            "https://-bad.example.com",
            "https://_internal.example.com",
            "https://internal_.example.com",
            "https://a_b.example.com",
            "https://café.example.com",
            "https://yily.example.com//api",
            "https://yily.example.com/api//",
            "https://yily.example.com/a%20b",
            "https://yily.example.com/./api",
            "https://yily.example.com/../api",
            "https://yily.example.com/api/..",
        ],
    )
    def test_malformed_base_urls_rejected(self, raw: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            normalize_base_url(raw, allow_insecure_http=True)
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL

    @pytest.mark.parametrize("bad_flag", ["yes", 1, 0, None])
    def test_non_bool_allow_insecure_http_rejected(self, bad_flag: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            normalize_base_url(
                "https://yily.example.com",
                allow_insecure_http=bad_flag,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL


class TestBuildEndpoint:
    def test_preserves_base_path_and_encodes_segments(self) -> None:
        base = normalize_base_url("https://yily.example.com/custom/prefix/")
        url = build_endpoint(
            base, "api", "v1", "environments", "ENV123456789012", "variables"
        )
        assert (
            url
            == "https://yily.example.com/custom/prefix/api/v1/environments/ENV123456789012/variables"
        )

    def test_encodes_reserved_characters_per_segment(self) -> None:
        base = "https://yily.example.com/base"
        url = build_endpoint(base, "a/b", "c?d#e", "x y")
        assert url == "https://yily.example.com/base/a%2Fb/c%3Fd%23e/x%20y"

    def test_no_segments_returns_base_url(self) -> None:
        assert (
            build_endpoint("https://yily.example.com/base")
            == "https://yily.example.com/base"
        )

    @pytest.mark.parametrize("bad_segment", ["", ".", "..", None, 123])
    def test_invalid_segments_rejected(self, bad_segment: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            build_endpoint(
                "https://yily.example.com",
                "api",
                bad_segment,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL
