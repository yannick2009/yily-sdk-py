"""Immutable SDK configuration with eager validation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ._errors import YilyError, YilyErrorCode
from ._transport import Transport, validate_transport
from ._utils import normalize_base_url

DEFAULT_TIMEOUT = 5.0

_TOKEN_PATTERN = re.compile(r"yily_[A-Za-z0-9_-]{32}\Z", re.ASCII)
_ENVIRONMENT_ID_PATTERN = re.compile(r"ENV[0-9A-Za-z]{12}\Z", re.ASCII)


def _validate_token(token: object) -> str:
    if token is None or token == "":
        raise YilyError(YilyErrorCode.MISSING_TOKEN, "yily: token is required")
    if not isinstance(token, str) or _TOKEN_PATTERN.fullmatch(token) is None:
        raise YilyError(
            YilyErrorCode.INVALID_TOKEN,
            "yily: token must be a valid Yily PAT",
        )
    return token


def _validate_environment_id(environment_id: object) -> str:
    if environment_id is None or environment_id == "":
        raise YilyError(
            YilyErrorCode.MISSING_ENVIRONMENT_ID,
            "yily: environment ID is required",
        )
    if (
        not isinstance(environment_id, str)
        or _ENVIRONMENT_ID_PATTERN.fullmatch(environment_id) is None
    ):
        raise YilyError(
            YilyErrorCode.INVALID_ENVIRONMENT_ID,
            "yily: environment ID must match ENV followed by 12 Base62 characters",
        )
    return environment_id


def _validate_timeout(timeout: object) -> float:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise YilyError(
            YilyErrorCode.INVALID_TIMEOUT,
            "yily: timeout must be a finite positive number of seconds",
        )
    try:
        timeout_float = float(timeout)
    except OverflowError as exc:
        raise YilyError(
            YilyErrorCode.INVALID_TIMEOUT,
            "yily: timeout must be a finite positive number of seconds",
        ) from exc

    if not math.isfinite(timeout_float) or timeout_float <= 0:
        raise YilyError(
            YilyErrorCode.INVALID_TIMEOUT,
            "yily: timeout must be a finite positive number of seconds",
        )
    return timeout_float


@dataclass(frozen=True, slots=True, kw_only=True)
class Config:
    """Validated, immutable configuration for the Yily SDK client.

    ``base_url`` must point to the root of the Yily instance (including any
    reverse-proxy prefix, without ``/api/v1``); the client appends ``/api/v1``
    explicitly when building API endpoints.
    """

    base_url: str
    environment_id: str
    token: str = field(repr=False)
    timeout: float = DEFAULT_TIMEOUT
    allow_insecure_http: bool = False
    transport: Transport | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.allow_insecure_http, bool):
            raise YilyError(
                YilyErrorCode.INVALID_BASE_URL,
                "yily: allow_insecure_http must be a bool",
            )

        normalized_url = normalize_base_url(
            self.base_url,
            allow_insecure_http=self.allow_insecure_http,
        )
        _validate_environment_id(self.environment_id)
        _validate_token(self.token)
        normalized_timeout = _validate_timeout(self.timeout)

        if self.transport is not None:
            validate_transport(self.transport)

        object.__setattr__(self, "base_url", normalized_url)
        object.__setattr__(self, "timeout", normalized_timeout)
