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
- Confirmed 20-code catalog (`MISSING_BASE_URL` through `INVALID_TRANSPORT`) and HTTP status mapping (`401` → `UNAUTHORIZED`, `404` → `NOT_FOUND`, other non-2xx → `API_ERROR`).
- Distinction between `VARIABLE_NOT_FOUND` (absent from batch `200` response) and HTTP `404` (`APIError` with `NOT_FOUND`, including missing explicit versions carrying the server `api_code`).

### HTTP Transport, Deadlines, and Cancellation

- Lightweight single-method `typing.Protocol` for optional custom transports (taking HTTP method, URL, headers, body, absolute deadline, and `threading.Event`; returning status, headers, and body).
- Standard transport built exclusively on the Python standard library.
- The SDK validates the base URL and sets the `Authorization` header.
- Global deadline covers an entire operation — including reading the full response body and multi-request operations such as `get_all()` — and applies to custom transports as well.
- Cooperative cancellation via `threading.Event`.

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

2. **Standard-library HTTP transport implementation:**
   - Choice between `http.client` and `urllib.request`.
   - Mechanisms for interrupting blocking I/O operations on cancellation (`threading.Event`) or deadline expiration.
   - Redirect handling and other transport edge-case behaviors.

3. **Exact transport `Protocol` signature:**
   - Exact method name, parameter types, and request/response structures for the single-method `typing.Protocol`.

4. **Exact `Config` and `Client` Python API details:**
   - Exact Python field names and types for `Config`.
   - Exact method signatures for `Client` operations (`get`, `get_version`, `get_all`, `load`).
   - Whether `Client` implements the context manager protocol (`__enter__` / `__exit__` / `close()`).
