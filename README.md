# Yily Python SDK

Official Python SDK for [Yily](https://github.com/yannick2009/yily), a lightweight configuration management tool.

> **Status:** Early development (pre-alpha). The SDK is under active implementation and is not yet published on PyPI.

## Philosophy

**Simple and effective.**

This SDK is designed for application developers who consume configurations from a Yily instance using a read-only Personal Access Token (PAT), without having to manage HTTP requests, headers, JSON parsing, or type conversions manually. It is synchronous, read-only, uses only the Python standard library at runtime, and intentionally stays independent of Yily administration workflows.

- **PyPI distribution / import name:** `yily`
- **Repository:** `yannick2009/yily-sdk-py`

## Requirements

- Python `>=3.11`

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
- [Yily Main Repository](https://github.com/yannick2009/yily)
- [Official SDK Guidelines](https://github.com/yannick2009/yily/blob/main/docs/sdk-guidelines.md)
- [Issue Tracker](https://github.com/yannick2009/yily-sdk-py/issues)

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
