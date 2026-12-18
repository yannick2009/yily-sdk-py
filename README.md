# Yily Python SDK

Official Python SDK for [Yily](https://github.com/yannick2009/yily), a lightweight configuration management tool.

> **Status:** `v0.1.0` core implementation complete. Not yet published on PyPI.

## Philosophy

**Simple and effective.**

This SDK lets application developers retrieve configuration values from a Yily instance using a read-only Personal Access Token (PAT) without managing HTTP requests, headers, JSON envelopes, or type conversions manually.

- **Synchronous & read-only:** Strictly focused on consuming configuration values (no administration workflows).
- **Zero runtime dependencies:** Built exclusively on the Python standard library (`Python >=3.11`).
- **Explicit configuration:** Credentials are always passed explicitly by your application — never implicitly loaded from environment variables.
- **Distribution / import name:** `yily`

## Requirements

- Python `>=3.11`

## Installation

Until `yily` is published on PyPI, install it directly from GitHub or a local checkout:

```bash
pip install "git+https://github.com/yannick2009/yily-sdk-py.git"
```

## Quick Start

Configure a `Client` with an immutable `Config`. `base_url` must point to the root of your Yily instance (including any reverse-proxy prefix, without `/api/v1`):

```python
import yily

config = yily.Config(
    base_url="https://yily.example.com",
    environment_id="ENV0123456789ab",
    token="yily_0123456789abcdef0123456789abcdef",
    timeout=5.0,  # optional, defaults to 5.0 seconds
)

client = yily.Client(config)

# Retrieve the active value of a single variable (names are normalized automatically)
db_host = client.get("DB_HOST")

# Retrieve a specific historical version (1 <= version <= 2**63 - 1)
legacy_key = client.get_version("API_KEY", 2)

# Retrieve all active variables in the environment
all_vars = client.get_all()
```

> **HTTPS & local development:** HTTPS is required by default. Literal loopback IP addresses (`127.0.0.0/8`, `::1`) are allowed over `http://`. For other HTTP targets (e.g., local Docker hostnames), explicitly set `allow_insecure_http=True`.

## Typed Configuration Loading (`load`)

Use `typing.Annotated` with `yily.Var` on a `dataclass` to fetch all mapped variables in a single batch request, convert them to native Python types, and construct a new instance atomically:

```python
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

import yily


@dataclass(frozen=True)
class AppConfig:
    db_host: Annotated[str, yily.Var("DB_HOST")]
    db_port: Annotated[int, yily.Var("DB_PORT")]
    debug: Annotated[bool, yily.Var("DEBUG")]
    request_timeout: Annotated[timedelta, yily.Var("REQUEST_TIMEOUT")]
    previous_secret: Annotated[str, yily.Var("APP_SECRET", version=1)]
    service_name: str = "billing-api"  # unmapped field keeps its default


app_config = client.load(AppConfig)
```

### Supported Native Types

| Python Type | Conversion Rules |
| --- | --- |
| `str` | Returned as-is (including empty string `""`). |
| `int` | Strict base-10 signed integer within 64-bit signed bounds (`-2**63` to `2**63 - 1`). |
| `float` | Decimal/exponent floats, `NaN`, and `Infinity`; overflow to infinity is rejected. |
| `bool` | Accepts `"true"`, `"false"`, `"1"`, `"0"`, `"t"`, `"f"`, `"T"`, `"F"`, `"TRUE"`, `"FALSE"`, `"True"`, `"False"`. |
| `datetime.timedelta` | Go/JS duration grammar (`ns`, `us`, `µs`, `μs`, `ms`, `s`, `m`, `h`, optional sign, fractions, bare `0`) within signed int64 nanosecond bounds. Must be **exact to the microsecond** — sub-microsecond remainders (such as `1ns` or `1.5µs`) raise `INVALID_VALUE` with no silent rounding. |

## Error Handling

All SDK exceptions inherit from `yily.YilyError` and expose a stable machine-readable `code` (`yily.YilyErrorCode`). Non-2xx HTTP responses raise `yily.APIError` (a subclass of `YilyError`) with `status_code`, `api_code`, and `message`:

```python
import yily

try:
    value = client.get("DB_HOST")
except yily.APIError as err:
    # HTTP 401 -> UNAUTHORIZED, HTTP 404 -> NOT_FOUND, other non-2xx -> API_ERROR
    print(
        f"API error {err.status_code} ({err.code}, api_code={err.api_code}): {err.message}"
    )
except yily.YilyError as err:
    if err.code == yily.YilyErrorCode.VARIABLE_NOT_FOUND:
        print("Variable does not exist in this environment")
    else:
        print(f"SDK error ({err.code}): {err.message}")
```

Note that a variable absent from a successful batch `200` response raises `YilyError(YilyErrorCode.VARIABLE_NOT_FOUND)`, whereas a missing explicit version or unknown environment returns an HTTP `404` surfaced as `APIError` with `code == YilyErrorCode.NOT_FOUND`. Conversion errors never expose secret values.

## Cancellation & Custom Transport

Every client operation accepts an optional keyword-only `cancel: threading.Event | None = None`:

```python
import threading

cancel = threading.Event()
value = client.get("DB_HOST", cancel=cancel)
```

For custom HTTP stacks or testing, pass any object implementing the single-method `yily.Transport` protocol (`send(request: TransportRequest) -> TransportResponse`) to `Config(transport=...)`.

## Known Limitations (v0.1)

- **Synchronous and read-only:** Async clients and write/admin operations are outside v0.1 scope.
- **Batch size:** The Yily batch endpoint accepts up to `1,000` unique variables per request; `get_all()` performs two requests (not an atomic snapshot) and does not chunk beyond `1,000` variables.
- **Loader targets:** Only `dataclass` types are supported in v0.1; optional/union field types (such as `str | None`) and `InitVar` fields are not supported yet.
- **Duration precision:** Python's `datetime.timedelta` has microsecond resolution, so durations with sub-microsecond remainders are rejected rather than rounded.
- **Cooperative cancellation:** `threading.Event` is checked between request phases and response chunks; blocked DNS lookups, TLS handshakes, or socket reads cannot be interrupted immediately in synchronous Python.

## Development Quick Start

The repository provides a reproducible [Nix](https://nixos.org/) development shell with [Just](https://github.com/casey/just) recipes matching the other Yily SDKs:

```bash
nix develop
just check
```

Run `just` to list all available recipes (`fmt`, `lint`, `test`, `check`, `build`, `format-nix`). For setup without Nix (`venv` + `pip`) and the full contribution workflow, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## Resources

- [Technical Documentation](docs/README.md)
- [SDK Functional Contract](docs/sdk-contract.md)
- [Technical Design Decisions](docs/design-decisions.md)
- [Yily Main Repository](https://github.com/yannick2009/yily)
- [Official SDK Guidelines](https://github.com/yannick2009/yily/blob/main/docs/sdk-guidelines.md)
- [Issue Tracker](https://github.com/yannick2009/yily-sdk-py/issues)

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
