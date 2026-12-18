# Technical Design Decisions

This document separates technical decisions **confirmed** with the maintainer from architecture topics that remain **open** and require further review before implementation.

## Confirmed Decisions

### Packaging and Compatibility

- **Repository:** `yannick2009/yily-sdk-py`
- **Importable package name:** `yily`
- **PyPI distribution name:** `yily`
- **Minimum Python version:** `3.11` (`requires-python = ">=3.11"`)
- **Runtime dependencies:** Python standard library only (`dependencies = []`)
- **Packaging layout:** `src/` layout built with Hatchling, exposing PEP 561 typing metadata (`py.typed`) and a single version source in `src/yily/__init__.py`.

### Execution Model, Configuration, and API

- **Synchronous initial SDK:** Async support is not part of the initial scope.
- **Read-only scope:** Strictly limited to reading configuration values via a read-scoped Personal Access Token (PAT).
- **Explicit configuration:** Passed explicitly to `Client(config)`; credentials are never loaded from environment variables.
- **Five functional config fields:** base URL, environment ID, PAT, optional timeout (default 5 seconds), and optional custom transport.
- **Core operations:** `Client(config)`, `get()`, `get_version()`, `get_all()`, and `load()`.
- **Batch retrieval & version rules:** Batch `POST` endpoint (`1`–`1,000` unique selections), active vs explicit version handling, atomic `load()` assignment, and conflict detection (`CONFLICTING_VARIABLE_VERSION`).

### Duration Parsing

- Grammar supports optional leading sign, standalone `0`, fractional components, and units `ns`, `us`, `µs`, `μs`, `ms`, `s`, `m`, `h`, consuming the entire input.
- Target type is `datetime.timedelta`, enforcing signed int64 nanosecond bounds and exact microsecond representability with no silent rounding (`INVALID_VALUE` for non-representable values such as `1ns` or `1.5µs`, without exposing the value).

### Error Model

- Base class `YilyError(Exception)` and `APIError(YilyError)` exposing `status_code`, `api_code`, and `message`.
- Confirmed 21-code catalog (`MISSING_BASE_URL` through `INVALID_TRANSPORT`) and HTTP status mapping (`401` → `UNAUTHORIZED`, `404` → `NOT_FOUND`, other non-2xx → `API_ERROR`).
- Distinction between `VARIABLE_NOT_FOUND` (absent from batch `200` response) and HTTP `404` (`APIError` with `NOT_FOUND`, including missing explicit versions carrying the server `api_code`).

### HTTP Transport, Deadlines, and Cancellation

- Lightweight single-method `Transport` (`typing.Protocol`) accepting an immutable `TransportRequest` (`method`, `url`, `deadline`, `headers`, `body`, `cancel`, `max_response_bytes`, `allow_insecure_http`) and returning an immutable `TransportResponse` (`status_code`, lowercase multi-value `headers` preserving duplicates such as `set-cookie`, `body`).
- Default transport (`StdlibHTTPTransport`) built exclusively on `http.client` with one connection per request closed in `finally`, `ssl.create_default_context()`, `Accept-Encoding: identity` (no automatic decompression), no automatic retries, and no automatic redirect following.
- HTTP 4xx and 5xx responses are returned normally by the transport; the SDK layer interprets them into `APIError`.
- URL validation runs before any transport invocation: HTTPS is required by default, literal loopback IPs (`127.0.0.0/8`, `::1`) are allowed over HTTP, other HTTP targets require `allow_insecure_http=True`, and embedded URL credentials are rejected.
- Default `max_response_bytes` is `10 MiB` (configurable), enforced via `Content-Length` and incremental chunked reading in the default transport, with a post-return safety check in the SDK (custom transports remain responsible for bounding memory during reads).
- Global monotonic deadline and cooperative `threading.Event` cancellation are checked before and after each request and between socket phases/chunks. Known Python synchronous networking limits (non-interruptible DNS lookups, TLS handshakes, and already-blocked socket reads) are documented rather than hidden; a bounded thread wrapper is deferred.

### Security

- HTTPS required outside local development.
- No logging or persistence of retrieved configuration values.
- No exposure of PATs or sensitive values in logs, error messages, or `repr()` outputs.

---

## Open Questions (Not Yet Decided)

The following topics remain open and must not be treated as final decisions yet:

1. **Loader field mapping mechanism:**
   - How Python structures declare Yily mapping metadata (e.g. `typing.Annotated` vs `dataclasses.field(metadata=...)`, or another idiomatic approach).
   - Exact target structure conventions (e.g. supported class types, in-place mutation vs returning a populated instance).

2. **Exact `Config` and `Client` Python API details:**
   - Exact Python field names and types for `Config`.
   - Exact method signatures for `Client` operations (`get`, `get_version`, `get_all`, `load`).
   - Whether `Client` implements the context manager protocol (`__enter__` / `__exit__` / `close()`).
