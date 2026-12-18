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
- **Explicit configuration:** `Config` is a `@dataclass(frozen=True, slots=True, kw_only=True)` with `base_url`, `environment_id`, `token` (`repr=False`), `timeout: float = 5.0`, `allow_insecure_http: bool = False`, and `transport: Transport | None = None`. Credentials are never loaded from environment variables.
- **`base_url` convention:** `base_url` represents the root of the Yily instance (preserving any reverse-proxy prefix, without `/api/v1`). `Client` explicitly appends `/api/v1/...` via `build_endpoint()`.
- **Core operations:** `Client(config)` (`TypeError` for non-`Config`, no artificial `close()` / context manager in v0.1), `get(name, *, cancel=None)`, `get_version(name, version, *, cancel=None)` (`1 <= version <= 2**63 - 1`, strict non-`bool` `int`), `get_all(*, cancel=None)` (single shared deadline, no client-side chunking above 1,000 variables), and `load(target, *, cancel=None)`.
- **Typed Loader (`load()`):**
  - Dataclasses only in v0.1; `Client.load(TargetDataclass)` returns a newly constructed instance (supports `frozen=True` and guarantees atomic loading).
  - Mapping uses `typing.Annotated[T, yily.Var(name, *, version=None)]`. `Var` is purely declarative; name (`INVALID_VARIABLE_NAME`), version (`INVALID_VERSION`), type (`UNSUPPORTED_TYPE`), and conflict (`CONFLICTING_VARIABLE_VERSION`) validation all run during pre-network inspection.
  - Non-`Var` metadata in `Annotated` is ignored; multiple `Var` markers on one field raise `INVALID_FIELD`.
  - Unmapped fields with `default` or `default_factory` keep their defaults; unmapped `init=False` fields are ignored; unmapped `init=True` fields without defaults, mapped `init=False` fields, `InitVar` fields, and unresolvable annotations raise `INVALID_FIELD` before any network call.
  - Optional/union types (such as `str | None`) are not supported in v0.1 and raise `UNSUPPORTED_TYPE`.
  - Dataclasses with no mapped fields return `target()` without making a network request.
  - Multiple fields requesting the same normalized variable and same version are deduplicated in the batch request and converted independently per field.
  - User exceptions raised inside `__post_init__` propagate unchanged.
- **Batch retrieval, envelopes & version rules:** Batch `POST` endpoint (`1`–`1,000` unique selections), active vs explicit version handling, atomic `load()` assignment, and conflict detection (`CONFLICTING_VARIABLE_VERSION`). HTTP status is authoritative: non-2xx always produces `APIError` (never exposing raw bodies), malformed 2xx produces `DECODE_FAILED`, absent/`null` `data` maps to `[]` (`GET .../variables`) or `{}` (`POST .../variables/values`), and `GET .../variables` items are strictly validated (`dict` with non-empty `str` `"name"`).

### Duration Parsing

- Grammar supports optional leading sign, standalone `0`, fractional components, and units `ns`, `us`, `µs`, `μs`, `ms`, `s`, `m`, `h`, consuming the entire input.
- Target type is `datetime.timedelta`, enforcing signed int64 nanosecond bounds and exact microsecond representability with no silent rounding (`INVALID_VALUE` for non-representable values such as `1ns` or `1.5µs`, without exposing the value).

### Error Model

- Base class `YilyError(Exception)` and `APIError(YilyError)` exposing `status_code`, `api_code`, and `message`.
- Confirmed 21-code catalog (`YilyErrorCode`, defined in `docs/sdk-contract.md`) and HTTP status mapping (`401` → `UNAUTHORIZED`, `404` → `NOT_FOUND`, other non-2xx → `API_ERROR`).
- Distinction between `VARIABLE_NOT_FOUND` (absent from batch `200` response) and HTTP `404` (`APIError` with `NOT_FOUND`, including missing explicit versions carrying the server `api_code`).

### HTTP Transport, Deadlines, and Cancellation

- Lightweight single-method `Transport` (`typing.Protocol`) accepting an immutable `TransportRequest` (`method`, `url`, `deadline`, `headers`, `body`, `cancel`, `max_response_bytes`, `allow_insecure_http`) and returning an immutable `TransportResponse` (`status_code`, lowercase multi-value `headers` preserving duplicates such as `set-cookie`, `body`).
- Default transport (`StdlibHTTPTransport`) built exclusively on `http.client` with one connection per request closed in `finally`, `ssl.create_default_context()`, `Accept-Encoding: identity` (no automatic decompression), no automatic retries, and no automatic redirect following.
- HTTP 4xx and 5xx responses are returned normally by the transport; the SDK layer interprets them into `APIError`.
- URL validation runs before any transport invocation: HTTPS is required by default, literal loopback IPs (`127.0.0.0/8`, `::1`) are allowed over HTTP, other HTTP targets require `allow_insecure_http=True`, and embedded URL credentials are rejected.
- The default `max_response_bytes` limit is `10 MiB`, enforced by the default transport through `Content-Length` checks and incremental response reading. The SDK also performs a post-return safety check. Custom transports remain responsible for bounding memory during reads.
- Global monotonic deadline and cooperative `threading.Event` cancellation are checked before and after each request and between socket phases/chunks. Known Python synchronous networking limits (non-interruptible DNS lookups, TLS handshakes, and already-blocked socket reads) are documented rather than hidden; a bounded thread wrapper is deferred.

### Security

- HTTPS required outside local development.
- No logging or persistence of retrieved configuration values.
- No exposure of PATs or sensitive values in logs, error messages, or `repr()` outputs.

---

## Deferred Beyond v0.1

All v0.1 core SDK design decisions are resolved and documented above. Potential future extensions include non-dataclass targets, optional/union field types, and a bounded transport wrapper. These topics are outside the current scope and may be revisited in a future version.
