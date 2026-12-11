"""SDK error model and HTTP status mapping."""

from enum import StrEnum


class YilyErrorCode(StrEnum):
    """Stable machine-readable error codes produced by the Yily SDK."""

    MISSING_BASE_URL = "MISSING_BASE_URL"
    INVALID_BASE_URL = "INVALID_BASE_URL"
    MISSING_TOKEN = "MISSING_TOKEN"
    INVALID_TOKEN = "INVALID_TOKEN"
    MISSING_ENVIRONMENT_ID = "MISSING_ENVIRONMENT_ID"
    INVALID_ENVIRONMENT_ID = "INVALID_ENVIRONMENT_ID"
    INVALID_TIMEOUT = "INVALID_TIMEOUT"
    INVALID_VARIABLE_NAME = "INVALID_VARIABLE_NAME"
    INVALID_VERSION = "INVALID_VERSION"
    VARIABLE_NOT_FOUND = "VARIABLE_NOT_FOUND"
    CONFLICTING_VARIABLE_VERSION = "CONFLICTING_VARIABLE_VERSION"
    UNSUPPORTED_TYPE = "UNSUPPORTED_TYPE"
    INVALID_VALUE = "INVALID_VALUE"
    INVALID_FIELD = "INVALID_FIELD"
    REQUEST_FAILED = "REQUEST_FAILED"
    ENCODE_FAILED = "ENCODE_FAILED"
    DECODE_FAILED = "DECODE_FAILED"
    API_ERROR = "API_ERROR"
    UNAUTHORIZED = "UNAUTHORIZED"
    NOT_FOUND = "NOT_FOUND"
    INVALID_TRANSPORT = "INVALID_TRANSPORT"


def error_code_for_http_status(status_code: int) -> YilyErrorCode:
    """Map a non-2xx HTTP status code to its SDK error code."""
    if status_code == 401:
        return YilyErrorCode.UNAUTHORIZED
    if status_code == 404:
        return YilyErrorCode.NOT_FOUND
    return YilyErrorCode.API_ERROR


class YilyError(Exception):
    """Base exception for all errors raised by the Yily SDK."""

    code: YilyErrorCode
    message: str

    def __init__(self, code: YilyErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class APIError(YilyError):
    """Exception raised when the Yily API returns a non-2xx HTTP response."""

    status_code: int
    api_code: str | None

    def __init__(
        self,
        status_code: int,
        message: str,
        *,
        code: YilyErrorCode | None = None,
        api_code: str | None = None,
    ) -> None:
        resolved_code = (
            code if code is not None else error_code_for_http_status(status_code)
        )
        super().__init__(resolved_code, message)
        self.status_code = status_code
        self.api_code = api_code
