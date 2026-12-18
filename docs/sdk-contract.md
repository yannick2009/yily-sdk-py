# SDK Functional Contract

This document captures the functional scope, public API contract, runtime behavior, error catalog, and security rules of the Yily Python SDK (`yily`). Architectural rationale and items deferred beyond v0.1 are tracked in [design-decisions.md](design-decisions.md).

## 1. Scope

- **Read-only consumer SDK:** Designed for application developers retrieving configuration variables from a Yily instance using a pre-provisioned read-scoped Personal Access Token (PAT).
- **No administration workflows:** The SDK must not manage variables, environments, Yily project/variable tags, or access token lifecycles. Mapping metadata is used solely to map fields to Yily variable names and optionally select a version.
- **Synchronous first:** The initial SDK API is synchronous.
- **Zero external runtime dependencies:** All runtime functionality relies exclusively on the Python standard library (`Python >=3.11`).

## 2. Configuration and Client

- Configuration is provided **explicitly** by the calling application via `Config` passed to `Client(config)`.
- The SDK **must not** read credentials from process environment variables.
- `Config` is an immutable, keyword-only dataclass (`@dataclass(frozen=True, slots=True, kw_only=True)`) validated eagerly at construction time with six fields:
  - `base_url: str` — root URL of the Yily instance (preserves any reverse-proxy path prefix, without `/api/v1`).
  - `environment_id: str` — environment identifier (`ENV` followed by 12 Base62 characters).
  - `token: str` — read-scoped Personal Access Token (`yily_` followed by 32 Base64URL characters; excluded from `repr()`).
  - `timeout: float = 5.0` — global per-operation timeout in seconds (finite and `> 0`).
  - `allow_insecure_http: bool = False` — opt-in flag allowing `http://` targets outside literal loopback IPs.
  - `transport: Transport | None = None` — optional custom HTTP transport; defaults to the standard-library transport when `None`.

## 3. Functional API

The public API surface consists of:

- `Client(config: Config)` — initializes a read-only client targeting the configured Yily instance and environment.
- `get(name: str, *, cancel: Event | None = None) -> str` — retrieves the **active** value of a single variable (normalizes the variable name; rejects invalid names with `INVALID_VARIABLE_NAME`).
- `get_version(name: str, version: int, *, cancel: Event | None = None) -> str` — retrieves a specific positive integer version (`1 <= version <= 2**63 - 1`, rejecting `bool`, non-integers, and out-of-range values with `INVALID_VERSION`, and invalid names with `INVALID_VARIABLE_NAME`).
- `get_all(*, cancel: Event | None = None) -> dict[str, str]` — retrieves all variables of the environment and their active values as a dictionary.
- `load(target: type[T], *, cancel: Event | None = None) -> T` — retrieves mapped variables for a dataclass type, converts values to native Python types, and returns a new instance.

## 4. Batch Retrieval and Version Selection

- `get()`, `get_version()`, and `load()` retrieve values through the read-only batch endpoint:
  - `POST /api/v1/environments/{environmentID}/variables/values`
  - Authentication header: `Authorization: Bearer <TOKEN>`
  - JSON response envelope: `{ "status", "message", "data" }`
- `get_all()` first lists the environment's variables, then retrieves their values through the same batch endpoint (returning `{}` without a batch `POST` if the environment has no variables; because it performs two requests, the result is not an atomic snapshot).
- **Batch constraints:** Each `POST` request accepts between `1` and `1,000` variable selections, with each variable name appearing at most once (duplicate selections are rejected by the API with HTTP 400).
- **Version selection and deduplication rules:**
  - An omitted or `0` version selects the active version.
  - A positive integer selects that historical version.
  - Active and versioned fields can be mixed in a single `load()` batch request.
  - Duplicate selections of the same normalized variable name with the **same** version are deduplicated before sending the batch `POST`.
  - Mapping the same normalized Yily variable to fields with **different** versions in one `load()` call must fail with `CONFLICTING_VARIABLE_VERSION`.
- **Missing vs empty values:**
  - An existing variable without an active version is returned with an empty string `""` and is accepted.
  - A requested variable that does not exist is omitted from `data` and must produce `VARIABLE_NOT_FOUND`.
  - An explicitly requested version that does not exist for an existing variable causes the API to return a server 404 error (see [Error Model](#7-error-model-and-error-codes)).

## 5. Loader Behavior and Type Conversions

The `load()` operation follows a 5-step pipeline:

1. Inspect the target dataclass and validate all field mappings before any network call.
2. Collect requested variable names and optional versions, deduplicating identical selections.
3. Retrieve all requested values in a single batch `POST` request.
4. Convert values into target native Python types.
5. **Atomic construction:** Instantiate and return a new target dataclass only if every validation, retrieval, and conversion succeeds.

Loader rules:

- **Target structures:** Dataclasses only in v0.1 (`frozen=True` supported).
- **Field mapping:** Declared with `typing.Annotated[T, yily.Var(name, *, version=None)]`. Non-`Var` metadata is ignored; multiple `Var` markers on one field raise `INVALID_FIELD`.
- **Supported native types:** `str`, `int` (signed 64-bit bounds), `float`, `bool`, and `datetime.timedelta`. Optional/union types (such as `str | None`) are not supported in v0.1 and raise `UNSUPPORTED_TYPE`.
- **Unmapped and special fields:** Unmapped fields with `default` or `default_factory` keep their defaults; unmapped `init=False` fields are ignored; unmapped `init=True` fields without defaults, mapped `init=False` fields, `InitVar` fields, and unresolvable annotations raise `INVALID_FIELD` before any network call.
- **No mapped fields:** A dataclass with no mapped fields returns `target()` without making a network request.
- **Deduplication and `__post_init__`:** Multiple fields mapped to the same normalized variable and version are deduplicated in the batch request and converted independently per field. Exceptions raised inside `__post_init__` propagate unchanged.
- Missing variables produce `VARIABLE_NOT_FOUND`; existing variables with empty values (`""`) are accepted; environment variables not mapped to a field are ignored.
- Conversion failures produce `INVALID_VALUE`, identifying the variable name and target type while **never** exposing the secret value.

## 6. Duration Grammar and Precision

Duration values are parsed according to the following confirmed rules:

- Optional leading sign (`+` or `-`).
- Standalone `0` is accepted.
- Fractional components are accepted.
- Accepted units: `ns`, `us`, `µs`, `μs`, `ms`, `s`, `m`, `h`.
- The entire input string must be consumed (no trailing garbage).
- Target Python type: `datetime.timedelta`.
- **Signed int64 nanosecond bounds:** Enforce the same signed 64-bit integer nanosecond range as the Go and JavaScript SDKs.
- **Exact microsecond representability:** Reject any value that is not exactly representable at microsecond precision. **No silent rounding** is allowed.
- Non-representable durations (for example `1ns` or `1.5µs`) must produce `INVALID_VALUE`, identifying the variable name and target type without exposing the value.

### Precision Difference vs Go and JS SDKs

Unlike Go's `time.Duration` (nanosecond integer resolution) and the JavaScript SDK (which validates signed int64 nanosecond bounds and returns floating-point milliseconds), Python's native `datetime.timedelta` has **microsecond** resolution. To avoid silent data loss, the Python SDK validates the same grammar and int64 nanosecond bounds, then strictly rejects sub-microsecond remainders with `INVALID_VALUE`.

## 7. Error Model and Error Codes

- Base exception class: `YilyError(Exception)`, carrying a stable machine-readable error code.
- API exception class: `APIError(YilyError)`, exposing:
  - `status_code`
  - `api_code`
  - `message`

### Confirmed Error Code Catalog

```text
MISSING_BASE_URL
INVALID_BASE_URL
MISSING_TOKEN
INVALID_TOKEN
MISSING_ENVIRONMENT_ID
INVALID_ENVIRONMENT_ID
INVALID_TIMEOUT
INVALID_VARIABLE_NAME
INVALID_VERSION
VARIABLE_NOT_FOUND
CONFLICTING_VARIABLE_VERSION
UNSUPPORTED_TYPE
INVALID_VALUE
INVALID_FIELD
REQUEST_FAILED
ENCODE_FAILED
DECODE_FAILED
API_ERROR
UNAUTHORIZED
NOT_FOUND
INVALID_TRANSPORT
```

### HTTP and Semantics Mapping

- HTTP `401` → `APIError` with code `UNAUTHORIZED`.
- HTTP `404` → `APIError` with code `NOT_FOUND`.
- Other non-2xx HTTP responses → `APIError` with code `API_ERROR`.
- **Missing variable vs HTTP 404:** A variable absent from a successful (`200`) batch response produces `VARIABLE_NOT_FOUND`, which is distinct from an HTTP `404` (`NOT_FOUND`).
- **Missing explicit version vs missing variable:** When an explicitly requested version does not exist for an existing variable, the Yily API returns an HTTP `404` error with its machine-readable API error code. Consistent with the Go and JS SDKs, the Python SDK surfaces this as `APIError` with `code="NOT_FOUND"`, `status_code=404`, and the server's `api_code` (no separate SDK error code is invented).
- **Conversion errors:** Must identify the variable name and target type, and must never expose the value.

## 8. HTTP Transport, Global Deadlines, and Cancellation

- **Custom transport:** Optional in `Config`, defined as a `typing.Protocol` (`Transport`) with a single method `send(request: TransportRequest) -> TransportResponse`:
  - `TransportRequest`: `method`, `url`, `deadline`, `headers`, `body`, `cancel`, `max_response_bytes` (default `10 MiB`), and `allow_insecure_http`.
  - `TransportResponse`: `status_code`, lowercase multi-value `headers` (preserving duplicates such as `set-cookie`), and `body`.
- **Standard transport:** Implemented using `http.client` only, with `Accept-Encoding: identity`, no automatic retries, and no automatic redirects. HTTP 4xx and 5xx responses are returned normally by the transport and interpreted by the SDK into `APIError`.
- **SDK responsibilities:** The SDK validates the request URL (enforcing HTTPS outside literal loopback IPs unless `allow_insecure_http=True`, and rejecting embedded credentials) and sets the `Authorization` header before invoking the transport.
- **Global deadline:** A single monotonic deadline (default timeout: 5 seconds) covers an entire operation — including reading the full response body and multi-request operations such as `get_all()`. Custom transports must honor `deadline`, `cancel`, and `max_response_bytes` cooperatively.
- **Cancellation:** Cooperative cancellation via `threading.Event` (checked between phases and body chunks; blocked DNS lookups, TLS handshakes, and socket reads cannot be interrupted immediately in synchronous Python).

## 9. Security Rules

- Authenticate exclusively with a read-scoped Personal Access Token (PAT).
- Never load credentials from process environment variables.
- Require **HTTPS** outside local development so PATs and configuration values are protected in transit.
- Never log or persist retrieved configuration values; return them directly to the caller.
- Never expose PATs or sensitive configuration values in logs, error messages, or `repr()` outputs.
- Validate configuration inputs explicitly so misconfigurations fail early and clearly.
