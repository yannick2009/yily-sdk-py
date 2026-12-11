# Yily Python SDK

Official Python SDK for [Yily](https://github.com/yannick2009/yily), a lightweight configuration management tool.

> **Status:** Early development (pre-alpha). The SDK API is currently being designed and the package is not yet published on PyPI.

## Philosophy

**Simple and effective.**

This SDK is designed for application developers who consume configurations from a Yily instance using a read-only Personal Access Token (PAT), without having to manage HTTP requests, headers, JSON parsing, or type conversions manually. It is synchronous, read-only, uses only the Python standard library at runtime, and intentionally stays independent of Yily administration workflows.

- **PyPI distribution / import name:** `yily`
- **Repository:** `yannick2009/yily-sdk-py`

## Requirements

- Python `>=3.11`

## Development Setup

Clone the repository and install the package with its development dependencies inside a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Code Quality and Tests

Run the same checks locally as those enforced by CI:

```bash
ruff format --check .
ruff check .
mypy
pytest
```

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## Resources

- [Technical Documentation](docs/README.md)
- [Yily Main Repository](https://github.com/yannick2009/yily)
- [Official SDK Guidelines](https://github.com/yannick2009/yily/blob/main/docs/sdk-guidelines.md)
- [Issue Tracker](https://github.com/yannick2009/yily-sdk-py/issues)

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
