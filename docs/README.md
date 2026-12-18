# Technical Documentation

This directory records the functional contract and technical design decisions for the official Yily Python SDK (`yily`).

## Documents

| Document | Purpose |
| --- | --- |
| [sdk-contract.md](sdk-contract.md) | Confirmed scope, API surface, batch and version rules, loader and duration contract, transport principles, error catalog, and security rules. |
| [design-decisions.md](design-decisions.md) | Confirmed technical decisions for v0.1 and potential future extensions deferred beyond the initial release. |

## Decision Status Overview

| Area | Status | Notes |
| --- | --- | --- |
| Packaging & runtime baseline (`yily`, Python `>=3.11`, stdlib-only) | Confirmed | Enforced in `pyproject.toml` and CI. |
| Execution model & `Config` (synchronous, read-only, explicit config) | Confirmed | Immutable `Config` (`frozen`, `slots`, `kw_only`) with eager validation. |
| Functional API, batch retrieval & version rules | Confirmed | `Client(config)`, `get()`, `get_version()`, `get_all()`, `load()`, batch `POST` endpoint, and strict envelope/version semantics confirmed. |
| Loader mapping & native conversions | Confirmed | `typing.Annotated` + `yily.Var(...)` on dataclasses (`Client.load(DataclassType) -> T`), atomic construction, supported native types, and strict duration grammar (`datetime.timedelta`). |
| Error model & 21-code machine catalog | Confirmed | `YilyError(Exception)`, `APIError` (`status_code`, `api_code`, `message`), and HTTP mappings confirmed. |
| HTTP transport, global deadline & `threading.Event` cancellation | Confirmed | Single-method `Transport` `Protocol`, `http.client` default transport, `10 MiB` limit, HTTPS default with loopback exception, cooperative cancellation. |
| Security rules (HTTPS, no env-var credentials, no logging/persistence) | Confirmed | Documented in [sdk-contract.md](sdk-contract.md). |

## Reference Priority

When making design or implementation choices, sources apply in this order:

1. Decisions explicitly confirmed with the maintainer (recorded here)
2. [Official Yily SDK Guidelines](https://github.com/yannick2009/yily/blob/main/docs/sdk-guidelines.md)
3. Python architectural conventions and best practices
4. Go (`yily-sdk-go`) and JavaScript/TypeScript (`yily-sdk-js`) SDKs as behavioral references only
