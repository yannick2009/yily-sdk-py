import pytest

import yily
from yily import APIError, YilyError, YilyErrorCode
from yily._errors import error_code_for_http_status

EXPECTED_ERROR_CODES = (
    "MISSING_BASE_URL",
    "INVALID_BASE_URL",
    "MISSING_TOKEN",
    "INVALID_TOKEN",
    "MISSING_ENVIRONMENT_ID",
    "INVALID_ENVIRONMENT_ID",
    "INVALID_TIMEOUT",
    "INVALID_VARIABLE_NAME",
    "INVALID_VERSION",
    "VARIABLE_NOT_FOUND",
    "CONFLICTING_VARIABLE_VERSION",
    "UNSUPPORTED_TYPE",
    "INVALID_VALUE",
    "INVALID_FIELD",
    "REQUEST_FAILED",
    "ENCODE_FAILED",
    "DECODE_FAILED",
    "API_ERROR",
    "UNAUTHORIZED",
    "NOT_FOUND",
    "INVALID_TRANSPORT",
)


def test_public_error_exports() -> None:
    assert yily.YilyError is YilyError
    assert yily.APIError is APIError
    assert yily.YilyErrorCode is YilyErrorCode
    assert {"APIError", "YilyError", "YilyErrorCode"}.issubset(set(yily.__all__))


def test_error_code_catalog_has_all_21_codes() -> None:
    members = list(YilyErrorCode)
    assert len(members) == 21
    assert [member.name for member in members] == list(EXPECTED_ERROR_CODES)
    assert [member.value for member in members] == list(EXPECTED_ERROR_CODES)


def test_error_codes_are_string_compatible() -> None:
    for expected in EXPECTED_ERROR_CODES:
        code = YilyErrorCode[expected]
        assert isinstance(code, str)
        assert code == expected
        assert str(code) == expected


def test_error_inheritance_hierarchy() -> None:
    assert issubclass(YilyError, Exception)
    assert issubclass(APIError, YilyError)


def test_yily_error_attributes_and_str() -> None:
    err = YilyError(YilyErrorCode.VARIABLE_NOT_FOUND, "variable not found")
    assert err.code is YilyErrorCode.VARIABLE_NOT_FOUND
    assert err.code == "VARIABLE_NOT_FOUND"
    assert err.message == "variable not found"
    assert str(err) == "variable not found"


@pytest.mark.parametrize(
    ("status_code", "expected_code"),
    [
        (401, YilyErrorCode.UNAUTHORIZED),
        (404, YilyErrorCode.NOT_FOUND),
        (400, YilyErrorCode.API_ERROR),
        (403, YilyErrorCode.API_ERROR),
        (422, YilyErrorCode.API_ERROR),
        (429, YilyErrorCode.API_ERROR),
        (500, YilyErrorCode.API_ERROR),
        (502, YilyErrorCode.API_ERROR),
        (503, YilyErrorCode.API_ERROR),
    ],
)
def test_http_status_mapping(
    status_code: int,
    expected_code: YilyErrorCode,
) -> None:
    assert error_code_for_http_status(status_code) is expected_code

    err = APIError(status_code, "server error", api_code="SERVER_CODE")
    assert err.code is expected_code
    assert err.status_code == status_code
    assert err.api_code == "SERVER_CODE"
    assert err.message == "server error"
    assert str(err) == "server error"


def test_api_error_defaults_and_explicit_code_override() -> None:
    err = APIError(500, "internal error")
    assert err.code is YilyErrorCode.API_ERROR
    assert err.status_code == 500
    assert err.api_code is None
    assert err.message == "internal error"

    overridden = APIError(
        400,
        "custom mapped error",
        code=YilyErrorCode.INVALID_VERSION,
        api_code="BAD_VERSION",
    )
    assert overridden.code is YilyErrorCode.INVALID_VERSION
    assert overridden.status_code == 400
    assert overridden.api_code == "BAD_VERSION"
