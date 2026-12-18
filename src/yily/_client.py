"""Read-only synchronous client for retrieving Yily configuration variables."""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from threading import Event
from typing import TypeVar

from ._config import Config
from ._conversions import convert
from ._errors import APIError, YilyError, YilyErrorCode
from ._loader import inspect_dataclass
from ._transport import (
    DEFAULT_MAX_RESPONSE_BYTES,
    StdlibHTTPTransport,
    Transport,
    TransportRequest,
    TransportResponse,
    send_request,
)
from ._utils import build_endpoint, normalize_variable_name

_MAX_INT64 = (1 << 63) - 1
_T = TypeVar("_T")


def _validate_version(version: object) -> int:
    if (
        not isinstance(version, int)
        or isinstance(version, bool)
        or not 1 <= version <= _MAX_INT64
    ):
        raise YilyError(
            YilyErrorCode.INVALID_VERSION,
            "yily: variable version must be an integer between 1 and 2^63 - 1",
        )
    return version


def _parse_error_envelope(body: bytes) -> tuple[str | None, str] | None:
    if not body:
        return None
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None

    if not isinstance(parsed, dict):
        return None

    raw_code = parsed.get("code")
    raw_message = parsed.get("message")
    if raw_code is not None and not isinstance(raw_code, str):
        return None
    if raw_message is not None and not isinstance(raw_message, str):
        return None

    api_code = raw_code or None
    message = raw_message or ""
    if api_code is None and not message:
        return None
    return api_code, message


def _to_api_error(response: TransportResponse) -> APIError:
    status = response.status_code
    envelope = _parse_error_envelope(response.body)
    if envelope is not None:
        api_code, detail = envelope
        if api_code is not None and detail:
            message = f"yily: api error (status {status}, code {api_code}): {detail}"
        elif api_code is not None:
            message = f"yily: api error (status {status}, code {api_code})"
        else:
            message = f"yily: api error (status {status}): {detail}"
        return APIError(status, message, api_code=api_code)

    if status == 401:
        return APIError(401, "yily: unauthorized")
    if status == 404:
        return APIError(404, "yily: not found")
    return APIError(status, f"yily: api error (status {status})")


def _parse_variable_list(data: object) -> list[str]:
    if data is None:
        return []
    if not isinstance(data, list):
        raise YilyError(
            YilyErrorCode.DECODE_FAILED,
            "yily: failed to decode response: variable list must be an array",
        )

    names: list[str] = []
    for item in data:
        if not isinstance(item, dict):
            raise YilyError(
                YilyErrorCode.DECODE_FAILED,
                "yily: failed to decode response: variable list item must be an object",
            )
        name = item.get("name")
        if not isinstance(name, str) or not name:
            raise YilyError(
                YilyErrorCode.DECODE_FAILED,
                "yily: failed to decode response: "
                "variable name must be a non-empty string",
            )
        names.append(name)
    return names


def _parse_values_map(data: object) -> dict[str, str]:
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise YilyError(
            YilyErrorCode.DECODE_FAILED,
            "yily: failed to decode response: variable values must be an object",
        )

    values: dict[str, str] = {}
    for key, value in data.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise YilyError(
                YilyErrorCode.DECODE_FAILED,
                "yily: failed to decode response: variable values must be strings",
            )
        values[key] = value
    return values


class Client:
    """Read-only synchronous client for a Yily environment."""

    def __init__(self, config: Config) -> None:
        if not isinstance(config, Config):
            raise TypeError("config must be a Config instance")
        self._config = config
        self._transport: Transport = (
            config.transport if config.transport is not None else StdlibHTTPTransport()
        )

    def __repr__(self) -> str:
        return (
            f"Client(base_url={self._config.base_url!r}, "
            f"environment_id={self._config.environment_id!r})"
        )

    def get(self, name: str, *, cancel: Event | None = None) -> str:
        """Retrieve the active value of a single variable.

        ``cancel`` is cooperative: it is checked between execution phases and
        response chunks, and cannot immediately interrupt a blocked socket call.
        """
        normalized = normalize_variable_name(name)
        deadline = time.monotonic() + self._config.timeout
        values = self._fetch_batch_values(
            [(normalized, 0)],
            deadline=deadline,
            cancel=cancel,
        )
        if normalized not in values:
            raise YilyError(
                YilyErrorCode.VARIABLE_NOT_FOUND,
                f'yily: variable "{normalized}" not found',
            )
        return values[normalized]

    def get_version(
        self,
        name: str,
        version: int,
        *,
        cancel: Event | None = None,
    ) -> str:
        """Retrieve a specific historical version of a single variable.

        ``cancel`` is cooperative: it is checked between execution phases and
        response chunks, and cannot immediately interrupt a blocked socket call.
        """
        validated_version = _validate_version(version)
        normalized = normalize_variable_name(name)
        deadline = time.monotonic() + self._config.timeout
        values = self._fetch_batch_values(
            [(normalized, validated_version)],
            deadline=deadline,
            cancel=cancel,
        )
        if normalized not in values:
            raise YilyError(
                YilyErrorCode.VARIABLE_NOT_FOUND,
                f'yily: variable "{normalized}" not found',
            )
        return values[normalized]

    def get_all(self, *, cancel: Event | None = None) -> dict[str, str]:
        """Retrieve all variables of the environment and their active values.

        Performs two requests (list names, then batch values) under a single
        overall deadline, so the returned dictionary is not an atomic snapshot.
        ``cancel`` is cooperative.
        """
        deadline = time.monotonic() + self._config.timeout
        data = self._request_json(
            "GET",
            self._build_url("variables"),
            deadline=deadline,
            cancel=cancel,
        )
        names = _parse_variable_list(data)
        if not names:
            return {}

        return self._fetch_batch_values(
            [(name, 0) for name in names],
            deadline=deadline,
            cancel=cancel,
        )

    def load(self, target: type[_T], *, cancel: Event | None = None) -> _T:
        """Load mapped variables into a new dataclass instance.

        All mapped fields are fetched in a single batch request, converted to
        their declared native types, and applied atomically when constructing
        ``target``. ``cancel`` is cooperative.
        """
        specs = inspect_dataclass(target)
        if not specs:
            return target()

        deadline = time.monotonic() + self._config.timeout
        values = self._fetch_batch_values(
            [(spec.variable_name, spec.version) for spec in specs],
            deadline=deadline,
            cancel=cancel,
        )

        converted: dict[str, object] = {}
        for spec in specs:
            if spec.variable_name not in values:
                raise YilyError(
                    YilyErrorCode.VARIABLE_NOT_FOUND,
                    f'yily: variable "{spec.variable_name}" not found',
                )
            converted[spec.field_name] = convert(
                values[spec.variable_name],
                spec.target_type,
                variable_name=spec.variable_name,
            )

        return target(**converted)

    def _build_url(self, *segments: str) -> str:
        return build_endpoint(
            self._config.base_url,
            "api",
            "v1",
            "environments",
            self._config.environment_id,
            *segments,
        )

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        deadline: float,
        cancel: Event | None,
        payload: object | None = None,
    ) -> object:
        headers: dict[str, str] = {
            "Authorization": f"Bearer {self._config.token}",
            "Accept": "application/json",
        }
        body: bytes | None = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            try:
                body = json.dumps(payload, allow_nan=False).encode("utf-8")
            except (TypeError, ValueError) as exc:
                raise YilyError(
                    YilyErrorCode.ENCODE_FAILED,
                    "yily: failed to encode request payload",
                ) from exc

        request = TransportRequest(
            method=method,
            url=url,
            deadline=deadline,
            headers=headers,
            body=body,
            cancel=cancel,
            max_response_bytes=DEFAULT_MAX_RESPONSE_BYTES,
            allow_insecure_http=self._config.allow_insecure_http,
        )
        response = send_request(self._transport, request)

        if not (200 <= response.status_code < 300):
            raise _to_api_error(response)

        try:
            parsed = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise YilyError(
                YilyErrorCode.DECODE_FAILED,
                "yily: failed to decode JSON response",
            ) from exc

        if not isinstance(parsed, dict):
            raise YilyError(
                YilyErrorCode.DECODE_FAILED,
                "yily: failed to decode response: expected a JSON object",
            )
        return parsed.get("data")

    def _fetch_batch_values(
        self,
        selections: Sequence[tuple[str, int]],
        *,
        deadline: float,
        cancel: Event | None,
    ) -> dict[str, str]:
        if not selections:
            return {}

        requested_versions: dict[str, int] = {}
        variables: list[dict[str, object]] = []
        for raw_name, version in selections:
            name = normalize_variable_name(raw_name)
            existing = requested_versions.get(name)
            if existing is not None:
                if existing != version:
                    raise YilyError(
                        YilyErrorCode.CONFLICTING_VARIABLE_VERSION,
                        f'yily: conflicting versions requested for variable "{name}"',
                    )
                continue

            requested_versions[name] = version
            entry: dict[str, object] = {"name": name}
            if version > 0:
                entry["version"] = version
            variables.append(entry)

        data = self._request_json(
            "POST",
            self._build_url("variables", "values"),
            deadline=deadline,
            cancel=cancel,
            payload={"variables": variables},
        )
        return _parse_values_map(data)
