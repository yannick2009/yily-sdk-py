"""HTTP transport protocol and stdlib implementation.

Cancellation is cooperative (cannot interrupt blocked DNS/TLS/socket calls).
Custom transports must honor ``deadline``, ``cancel``, and ``max_response_bytes``.
"""

from __future__ import annotations

import http.client
import ipaddress
import math
import re
import ssl
import time
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from threading import Event
from typing import Protocol, runtime_checkable

from yily._errors import YilyError, YilyErrorCode

DEFAULT_MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MiB
_READ_CHUNK_SIZE = 64 * 1024  # 64 KiB
_HTTP_TOKEN_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+\Z", re.ASCII)


def _is_valid_header_value(value: str) -> bool:
    return all(
        ch == "\t" or (0x20 <= ord(ch) <= 0xFF and ord(ch) != 0x7F) for ch in value
    )


@dataclass(frozen=True, slots=True)
class TransportRequest:
    """HTTP request context for ``Transport`` (treat ``headers`` as read-only)."""

    method: str
    url: str
    deadline: float
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    body: bytes | None = field(default=None, repr=False)
    cancel: Event | None = None
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES
    allow_insecure_http: bool = False


@dataclass(frozen=True, slots=True)
class TransportResponse:
    """HTTP response with lowercase header names mapped to ``tuple[str, ...]``."""

    status_code: int
    headers: Mapping[str, tuple[str, ...]]
    body: bytes = field(repr=False)

    def header(self, name: str) -> str | None:
        """Return the first value for ``name`` (case-insensitive), or ``None``."""
        values = self.headers.get(name.lower())
        return values[0] if values else None


@runtime_checkable
class Transport(Protocol):
    """Minimal HTTP transport protocol.

    ``send`` must return a ``TransportResponse`` with ``tuple[str, ...]`` header values.
    """

    def send(self, request: TransportRequest) -> TransportResponse: ...


def validate_transport(transport: object) -> None:
    """Validate that an object satisfies the runtime ``Transport`` contract."""
    if not isinstance(transport, Transport) or not callable(
        getattr(transport, "send", None)
    ):
        raise YilyError(
            YilyErrorCode.INVALID_TRANSPORT,
            "yily: transport must implement a callable send(request) method",
        )


def _is_literal_loopback_ip(hostname: str) -> bool:
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return False
    return address.is_loopback


def validate_request_url(
    url: str,
    *,
    allow_insecure_http: bool = False,
) -> urllib.parse.SplitResult:
    """Validate a request URL against scheme, authority, and HTTPS rules."""
    if not isinstance(allow_insecure_http, bool):
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: allow_insecure_http must be a bool",
        )

    if not isinstance(url, str) or not url:
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: request URL must be an absolute HTTP or HTTPS URL",
        )

    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: request URL must not contain whitespace or control characters",
        )

    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError as exc:
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: request URL is malformed",
        ) from exc

    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: request URL must use http or https scheme",
        )

    if not parsed.hostname:
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: request URL must include a valid host",
        )

    if parsed.username is not None or parsed.password is not None:
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: request URL must not contain embedded credentials",
        )

    if parsed.fragment != "" or "#" in url:
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: request URL must not contain a fragment",
        )

    try:
        _ = parsed.port
    except ValueError as exc:
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: request URL contains an invalid port",
        ) from exc

    if (
        scheme == "http"
        and not allow_insecure_http
        and not _is_literal_loopback_ip(parsed.hostname)
    ):
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: insecure HTTP is only allowed for literal loopback IPs "
            "unless allow_insecure_http=True",
        )

    return parsed


def _check_deadline_and_cancel(deadline: float, cancel: Event | None) -> float:
    if cancel is not None and cancel.is_set():
        raise YilyError(YilyErrorCode.REQUEST_FAILED, "yily: request cancelled")

    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise YilyError(YilyErrorCode.REQUEST_FAILED, "yily: request timed out")
    return remaining


def _normalize_response_headers(
    raw_headers: object,
) -> dict[str, tuple[str, ...]]:
    if not isinstance(raw_headers, Mapping):
        raise YilyError(
            YilyErrorCode.INVALID_TRANSPORT,
            "yily: transport returned invalid response headers",
        )

    grouped: dict[str, list[str]] = {}
    for key, values in raw_headers.items():
        if not isinstance(key, str) or _HTTP_TOKEN_RE.fullmatch(key) is None:
            raise YilyError(
                YilyErrorCode.INVALID_TRANSPORT,
                "yily: transport returned an invalid header name",
            )
        if not isinstance(values, tuple) or not all(
            isinstance(item, str) and _is_valid_header_value(item) for item in values
        ):
            raise YilyError(
                YilyErrorCode.INVALID_TRANSPORT,
                "yily: transport returned an invalid header value",
            )
        grouped.setdefault(key.lower(), []).extend(values)

    return {k: tuple(v) for k, v in grouped.items()}


def _validate_response(
    response: object,
    *,
    max_response_bytes: int,
) -> TransportResponse:
    if not isinstance(response, TransportResponse):
        raise YilyError(
            YilyErrorCode.INVALID_TRANSPORT,
            "yily: transport must return a TransportResponse",
        )

    if (
        isinstance(response.status_code, bool)
        or not isinstance(response.status_code, int)
        or not (100 <= response.status_code <= 599)
    ):
        raise YilyError(
            YilyErrorCode.INVALID_TRANSPORT,
            "yily: transport returned an invalid HTTP status code",
        )

    if not isinstance(response.body, bytes):
        raise YilyError(
            YilyErrorCode.INVALID_TRANSPORT,
            "yily: transport response body must be bytes",
        )

    if len(response.body) > max_response_bytes:
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: response body exceeds maximum allowed size",
        )

    normalized_headers = _normalize_response_headers(response.headers)
    return TransportResponse(
        status_code=response.status_code,
        headers=normalized_headers,
        body=response.body,
    )


def _validate_deadline(deadline: object) -> float:
    if isinstance(deadline, bool) or not isinstance(deadline, (int, float)):
        raise YilyError(
            YilyErrorCode.INVALID_TIMEOUT,
            "yily: request deadline must be a finite monotonic timestamp",
        )

    try:
        deadline_float = float(deadline)
    except OverflowError as exc:
        raise YilyError(
            YilyErrorCode.INVALID_TIMEOUT,
            "yily: request deadline must be a finite monotonic timestamp",
        ) from exc

    if not math.isfinite(deadline_float):
        raise YilyError(
            YilyErrorCode.INVALID_TIMEOUT,
            "yily: request deadline must be a finite monotonic timestamp",
        )

    return deadline_float


def _validate_request(request: object) -> float:
    if not isinstance(request, TransportRequest):
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: request must be a TransportRequest",
        )

    if (
        not isinstance(request.method, str)
        or _HTTP_TOKEN_RE.fullmatch(request.method) is None
    ):
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: request method must be a valid HTTP token",
        )

    if not isinstance(request.headers, Mapping) or not all(
        isinstance(k, str)
        and _HTTP_TOKEN_RE.fullmatch(k) is not None
        and isinstance(v, str)
        and _is_valid_header_value(v)
        for k, v in request.headers.items()
    ):
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: request headers contain an invalid name or value",
        )

    if request.body is not None and not isinstance(request.body, bytes):
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: request body must be bytes or None",
        )

    if request.cancel is not None and not callable(
        getattr(request.cancel, "is_set", None)
    ):
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: cancel must be None or a threading.Event-compatible object",
        )

    if not isinstance(request.allow_insecure_http, bool):
        raise YilyError(
            YilyErrorCode.INVALID_BASE_URL,
            "yily: allow_insecure_http must be a bool",
        )

    deadline = _validate_deadline(request.deadline)

    if (
        isinstance(request.max_response_bytes, bool)
        or not isinstance(request.max_response_bytes, int)
        or request.max_response_bytes <= 0
    ):
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: max_response_bytes must be a positive integer",
        )

    return deadline


def send_request(
    transport: Transport,
    request: TransportRequest,
) -> TransportResponse:
    """Execute ``request`` with pre/post deadline, cancel, URL, and response checks."""
    validate_transport(transport)
    deadline = _validate_request(request)

    _check_deadline_and_cancel(deadline, request.cancel)
    validate_request_url(
        request.url,
        allow_insecure_http=request.allow_insecure_http,
    )

    try:
        raw_response = transport.send(request)
    except YilyError:
        raise
    except TimeoutError as exc:
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: request timed out",
        ) from exc
    except Exception as exc:
        raise YilyError(
            YilyErrorCode.REQUEST_FAILED,
            "yily: HTTP transport request failed",
        ) from exc

    # Re-check cancellation and deadline after the transport returns.
    _check_deadline_and_cancel(deadline, request.cancel)

    return _validate_response(
        raw_response,
        max_response_bytes=request.max_response_bytes,
    )


class StdlibHTTPTransport:
    """Default ``http.client`` transport (no retries/redirects; returns 4xx/5xx)."""

    def __init__(self, *, ssl_context: ssl.SSLContext | None = None) -> None:
        self._ssl_context = (
            ssl_context if ssl_context is not None else ssl.create_default_context()
        )

    def send(self, request: TransportRequest) -> TransportResponse:
        """Send a single HTTP request using ``http.client``."""
        deadline = _validate_request(request)
        parsed = validate_request_url(
            request.url,
            allow_insecure_http=request.allow_insecure_http,
        )
        remaining = _check_deadline_and_cancel(deadline, request.cancel)

        scheme = parsed.scheme.lower()
        hostname = parsed.hostname
        assert hostname is not None  # guaranteed by validate_request_url
        port = parsed.port

        target = parsed.path or "/"
        if parsed.query:
            target = f"{target}?{parsed.query}"

        req_headers = dict(request.headers)
        if not any(k.lower() == "accept-encoding" for k in req_headers):
            req_headers["Accept-Encoding"] = "identity"

        conn: http.client.HTTPConnection
        if scheme == "https":
            conn = http.client.HTTPSConnection(
                hostname,
                port=port,
                timeout=remaining,
                context=self._ssl_context,
            )
        else:
            conn = http.client.HTTPConnection(
                hostname,
                port=port,
                timeout=remaining,
            )

        try:
            conn.connect()

            remaining = _check_deadline_and_cancel(deadline, request.cancel)
            if conn.sock is not None:
                conn.sock.settimeout(remaining)

            conn.request(
                request.method,
                target,
                body=request.body,
                headers=req_headers,
            )

            remaining = _check_deadline_and_cancel(deadline, request.cancel)
            if conn.sock is not None:
                conn.sock.settimeout(remaining)

            response = conn.getresponse()

            grouped_headers: dict[str, list[str]] = {}
            for key, value in response.headers.items():
                grouped_headers.setdefault(key.lower(), []).append(value)
            normalized_headers = {k: tuple(v) for k, v in grouped_headers.items()}

            _check_content_length(normalized_headers, request.max_response_bytes)
            body = _read_bounded_body(
                response,
                conn,
                deadline=deadline,
                cancel=request.cancel,
                max_response_bytes=request.max_response_bytes,
            )

            return TransportResponse(
                status_code=response.status,
                headers=normalized_headers,
                body=body,
            )
        except YilyError:
            raise
        except TimeoutError as exc:
            raise YilyError(
                YilyErrorCode.REQUEST_FAILED,
                "yily: request timed out",
            ) from exc
        except (OSError, http.client.HTTPException) as exc:
            raise YilyError(
                YilyErrorCode.REQUEST_FAILED,
                "yily: HTTP request failed",
            ) from exc
        finally:
            conn.close()


def _check_content_length(
    headers: Mapping[str, tuple[str, ...]],
    max_response_bytes: int,
) -> None:
    """Reject valid ``Content-Length`` above limit; ignore malformed values."""
    values = headers.get("content-length")
    if not values:
        return

    for raw_length in values:
        stripped = raw_length.strip()
        if stripped.isascii() and stripped.isdigit():
            digits = stripped.lstrip("0") or "0"
            if len(digits) > 19 or int(digits) > max_response_bytes:
                raise YilyError(
                    YilyErrorCode.REQUEST_FAILED,
                    "yily: response body exceeds maximum allowed size",
                )


def _read_bounded_body(
    response: http.client.HTTPResponse,
    conn: http.client.HTTPConnection,
    *,
    deadline: float,
    cancel: Event | None,
    max_response_bytes: int,
) -> bytes:
    chunks: list[bytes] = []
    total_read = 0

    while True:
        remaining = _check_deadline_and_cancel(deadline, cancel)
        if conn.sock is not None:
            conn.sock.settimeout(remaining)

        budget = max_response_bytes - total_read
        to_read = min(_READ_CHUNK_SIZE, budget + 1)
        chunk = response.read(to_read)
        if not chunk:
            break

        total_read += len(chunk)
        if total_read > max_response_bytes:
            raise YilyError(
                YilyErrorCode.REQUEST_FAILED,
                "yily: response body exceeds maximum allowed size",
            )
        chunks.append(chunk)

    return b"".join(chunks)
