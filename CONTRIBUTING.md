# Contributing to Yily Python SDK

Thank you for your interest in contributing to the official Python SDK for Yily. Bug reports, feature ideas, documentation improvements, and code contributions are welcome.

## Before You Start

- Open an issue before working on a large change.
- Keep changes focused and easy to review.
- Do not include secrets, credentials, Personal Access Tokens, or personal data in commits.

## Principles

All contributions should follow:

1. The [official Yily SDK Guidelines](https://github.com/yannick2009/yily/blob/main/docs/sdk-guidelines.md).
2. Idiomatic, readable, and maintainable Python (`>=3.11`).
3. Strict static typing (`mypy` in strict mode, PEP 561 `py.typed`).
4. Zero external runtime dependencies — the SDK runtime must rely exclusively on the Python standard library.
5. Careful handling of Personal Access Tokens and sensitive configuration values (never commit `.env` files, and never leak tokens in logs or error messages).

## Development Setup

First, fork the `yily-sdk-py` repository on GitHub. Then clone your fork, configure the `upstream` remote, and set up a local virtual environment:

```bash
git clone https://github.com/<your-github-username>/yily-sdk-py.git
cd yily-sdk-py
git remote add upstream https://github.com/yannick2009/yily-sdk-py.git
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Create your branch from the up-to-date `develop` branch before making changes:

```bash
git fetch upstream
git switch -c <type>/<short-description> upstream/develop
```

## Running Checks

Run the checks often while you work, and always before pushing:

```bash
ruff format --check .
ruff check .
mypy
pytest
```

To automatically format code with Ruff:

```bash
ruff format .
```

All pull requests targeting `develop` or `main` are automatically verified by GitHub Actions across Python 3.11 through 3.15.

## Branches

Every branch must use a type prefix and a short kebab-case description:

```text
<type>/<short-description>
```

Use one of these types:

- `feat`: new feature
- `fix`: bug fix
- `chore`: maintenance or configuration
- `docs`: documentation
- `refactor`: code change without behavior change
- `test`: tests

Examples: `feat/client-config`, `fix/env-parsing`, `docs/update-readme`.

## Commits

Every commit must use the same type prefix:

```text
<type>: <short description>
```

Examples: `feat: add client configuration` or `chore: update dev dependencies`.

## Pull Requests

- Target the `develop` branch.
- Explain what changed and why.
- Mention the issue related to the change, if there is one.
- Include the checks you ran.
- Keep the pull request focused on one subject.
