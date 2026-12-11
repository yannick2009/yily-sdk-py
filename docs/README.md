# Technical Documentation

This directory records the functional contract and technical design decisions for the official Yily Python SDK (`yily`).

## Documents

| Document | Purpose |
| --- | --- |
| [sdk-contract.md](sdk-contract.md) | Confirmed scope, API surface, batch and version rules, loader and duration contract, transport principles, error catalog, and security rules. |
| [design-decisions.md](design-decisions.md) | Summary of confirmed technical decisions and open architecture questions still under review. |

## Decision Status Overview

| Area | Status | Notes |
| --- | --- | --- |
| Packaging & runtime baseline (`yily`, Python `>=3.11`, stdlib-only) | Confirmed | Enforced in `pyproject.toml` and CI. |
| Execution model (synchronous, read-only, explicit config) | Confirmed | Five functional config fields confirmed; exact Python field names/types remain to be finalized. |
| Functional API, batch retrieval & version rules | Confirmed | `Client(config)`, `get()`, `get_version()`, `get_all()`, `load()`, batch `POST` endpoint, and version semantics confirmed. |
| Loader functional behavior & native conversions | Confirmed | Atomic assignment, supported native types, and strict duration grammar (`datetime.timedelta`) confirmed. |
| Error model & 21-code machine catalog | Confirmed | `YilyError(Exception)`, `APIError` (`status_code`, `api_code`, `message`), and HTTP mappings confirmed. |
| Custom HTTP transport principles, global deadline & `threading.Event` cancellation | Confirmed | Single-method `typing.Protocol` contract principles confirmed; stdlib backend and edge cases remain open. |
| Security rules (HTTPS, no env-var credentials, no logging/persistence) | Confirmed | Documented in [sdk-contract.md](sdk-contract.md). |
| Loader Python field mapping mechanism | Open | `typing.Annotated` vs `dataclasses.field(metadata=...)` not yet decided. |
| Standard HTTP transport implementation & blocking cancellation | Open | `http.client` vs `urllib.request`, exact protocol signature, blocking interruption, and redirect/edge-case behaviors remain open. |

## Reference Priority

When making design or implementation choices, sources apply in this order:

1. Decisions explicitly confirmed with the maintainer (recorded here)
2. [Official Yily SDK Guidelines](https://github.com/yannick2009/yily/blob/main/docs/sdk-guidelines.md)
3. Python architectural conventions and best practices
4. Go (`yily-sdk-go`) and JavaScript/TypeScript (`yily-sdk-js`) SDKs as behavioral references only
