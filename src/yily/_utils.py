"""Base URL, variable name and endpoint helpers shared by the SDK."""

import ipaddress
import re
from urllib.parse import quote, urlsplit

from ._errors import YilyError, YilyErrorCode

_VARIABLE_NAME_PATTERN = re.compile(r"[A-Z0-9_]{1,255}", re.ASCII)
_BRACKETED_AUTHORITY_PATTERN = re.compile(
    r"\[([0-9A-Fa-f:.]+)\](?::([0-9]{1,5}))?", re.ASCII
)
_PLAIN_AUTHORITY_PATTERN = re.compile(r"([^:\[\]]+)(?::([0-9]{1,5}))?", re.ASCII)
_HOST_LABEL_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)
# A host whose last label looks numeric is parsed as IPv4 by resolvers
# ("127.1", "0x7f.1"), so it must be a strict IPv4 literal or be rejected.
_NUMERIC_LABEL_PATTERN = re.compile(r"[0-9]+|0x[0-9a-f]*", re.ASCII)
_MAX_HOSTNAME_LENGTH = 253
_MAX_PORT = 65535


def normalize_variable_name(name: object) -> str:
    """Upper-case ``name`` and join whitespace runs with ``_``, like the server."""
    if not isinstance(name, str):
        raise _invalid_variable_name()

    parts = name.split()
    if not parts or not all(part.isascii() for part in parts):
        raise _invalid_variable_name()

    normalized = "_".join(parts).upper()
    if _VARIABLE_NAME_PATTERN.fullmatch(normalized) is None:
        raise _invalid_variable_name()
    return normalized


def normalize_base_url(base_url: object, *, allow_insecure_http: bool = False) -> str:
    """Validate ``base_url`` and return its normalized form.

    The scheme and host are lower-cased and one trailing slash is removed; any
    other deviation from a plain ``scheme://host[:port][/path]`` is rejected.
    """
    if not isinstance(allow_insecure_http, bool):
        raise _invalid_base_url("allow_insecure_http must be a bool")
    if base_url is None or base_url == "":
        raise YilyError(YilyErrorCode.MISSING_BASE_URL, "yily: base URL is required")
    if not isinstance(base_url, str):
        raise _invalid_base_url("base URL must be a string")
    if not base_url.isascii() or any(_is_forbidden_char(ch) for ch in base_url):
        raise _invalid_base_url("base URL contains forbidden characters")
    if "?" in base_url or "#" in base_url:
        raise _invalid_base_url("base URL must not contain a query or fragment")

    try:
        parts = urlsplit(base_url)
    except ValueError as exc:
        raise _invalid_base_url("base URL is malformed") from exc

    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise _invalid_base_url("base URL must use http or https")

    host, port = _parse_authority(parts.netloc)
    path = _normalize_path(parts.path)

    if scheme == "http" and not allow_insecure_http and not _is_loopback_ip(host):
        raise _invalid_base_url(
            "HTTP is only allowed for loopback IPs unless allow_insecure_http=True"
        )

    authority = f"[{host}]" if ":" in host else host
    if port is not None:
        authority = f"{authority}:{port}"
    return f"{scheme}://{authority}{path}"


def build_endpoint(base_url: str, *segments: str) -> str:
    """Append percent-encoded path ``segments`` to a normalized ``base_url``.

    Each segment is encoded on its own, so ``/`` and other reserved characters
    can never alter the path structure. ``urljoin`` is avoided on purpose: it
    would drop the configured base path.
    """
    encoded: list[str] = []
    for segment in segments:
        if not isinstance(segment, str) or segment in ("", ".", ".."):
            raise _invalid_base_url("invalid endpoint path segment")
        encoded.append(quote(segment, safe=""))

    if not encoded:
        return base_url
    return f"{base_url}/{'/'.join(encoded)}"


def _parse_authority(netloc: str) -> tuple[str, int | None]:
    if not netloc:
        raise _invalid_base_url("base URL must include a host")
    if "@" in netloc:
        raise _invalid_base_url("base URL must not contain credentials")

    bracketed = _BRACKETED_AUTHORITY_PATTERN.fullmatch(netloc)
    if bracketed is not None:
        host, port_text = bracketed.groups()
        try:
            ipaddress.IPv6Address(host)
        except ValueError as exc:
            raise _invalid_base_url("base URL has an invalid IPv6 host") from exc
        return host.lower(), _parse_port(port_text)

    plain = _PLAIN_AUTHORITY_PATTERN.fullmatch(netloc)
    if plain is None:
        raise _invalid_base_url("base URL has a malformed authority")
    host_text, port_text = plain.groups()
    host = host_text.lower()
    _validate_hostname(host)
    return host, _parse_port(port_text)


def _validate_hostname(host: str) -> None:
    labels = host.split(".")
    if len(host) > _MAX_HOSTNAME_LENGTH or not all(
        _HOST_LABEL_PATTERN.fullmatch(label) for label in labels
    ):
        raise _invalid_base_url("base URL has an invalid host")

    if _NUMERIC_LABEL_PATTERN.fullmatch(labels[-1]) is not None:
        try:
            ipaddress.IPv4Address(host)
        except ValueError as exc:
            raise _invalid_base_url("base URL has an ambiguous IPv4 host") from exc


def _parse_port(port_text: str | None) -> int | None:
    if port_text is None:
        return None
    port = int(port_text)
    if not 1 <= port <= _MAX_PORT:
        raise _invalid_base_url("base URL has an invalid port")
    return port


def _normalize_path(path: str) -> str:
    if "//" in path or "%" in path:
        raise _invalid_base_url("base URL has an invalid path")
    if any(segment in (".", "..") for segment in path.split("/")):
        raise _invalid_base_url("base URL has an invalid path")
    return path.removesuffix("/")


def _is_loopback_ip(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    # Python 3.13+ reports IPv4-mapped addresses (::ffff:127.0.0.1) as loopback;
    # they are deliberately not part of the loopback exception.
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return False
    return address.is_loopback


def _is_forbidden_char(ch: str) -> bool:
    return ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F or ch == "\\"


def _invalid_base_url(detail: str) -> YilyError:
    return YilyError(YilyErrorCode.INVALID_BASE_URL, f"yily: {detail}")


def _invalid_variable_name() -> YilyError:
    return YilyError(
        YilyErrorCode.INVALID_VARIABLE_NAME,
        "yily: variable name must normalize to [A-Z0-9_]{1,255}",
    )
