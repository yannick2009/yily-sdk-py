# Contributing to Yily Python SDK

Thank you for your interest in contributing to the official Python SDK for Yily (`yily`). Bug reports, documentation improvements, tests, and code contributions from both internal maintainers and external contributors are welcome.

## Before You Start

- Review the [technical documentation](docs/README.md) and the [official Yily SDK Guidelines](https://github.com/yannick2009/yily/blob/main/docs/sdk-guidelines.md) before proposing architectural changes.
- Open an issue before starting work on a large or non-trivial change.
- Keep contributions focused on a single topic so they remain easy to review.
- Never commit secrets, Personal Access Tokens (PATs), `.env` files, or personal data.

## Engineering Principles

All contributions must follow:

1. **SDK Guidelines:** Consistency with the [cross-language specification](https://github.com/yannick2009/yily/blob/main/docs/sdk-guidelines.md) and the confirmed decisions in [docs/](docs/README.md).
2. **Idiomatic Python (`>=3.11`):** Clear, readable, and maintainable code without unnecessary abstractions.
3. **Strict Static Typing:** Full type annotations verified by `mypy` in strict mode, preserving PEP 561 `py.typed` compatibility.
4. **Zero External Runtime Dependencies:** The SDK runtime relies exclusively on the Python standard library.
5. **Secret Safety:** Never log, persist, or expose PATs or configuration values in error messages or `repr()` outputs.

## Local Development Setup

### Prerequisites

- Git
- **Recommended:** [Nix](https://nixos.org/) (with flakes enabled) — provides Python, Ruff, Mypy, Pytest, build tools, `nixfmt`, and `just` automatically.
- **Without Nix:** Python `>=3.11`.

### 1. Clone the Repository

**Maintainers / collaborators with repository access:**

```bash
git clone https://github.com/yannick2009/yily-sdk-py.git
cd yily-sdk-py
```

**External contributors (fork workflow):**

Fork `yannick2009/yily-sdk-py` on GitHub, then clone your fork and add the official repository as `upstream`:

```bash
git clone https://github.com/<your-github-username>/yily-sdk-py.git
cd yily-sdk-py
git remote add upstream https://github.com/yannick2009/yily-sdk-py.git
```

### 2. Enter the Development Environment

**Recommended (Nix + Just):**

```bash
nix develop
```

The Nix shell provides Python, `ruff`, `mypy`, `pytest`, `build`, `hatchling`, `nixfmt`, and `just`, and prepares a reusable editable install outside the repository so `just check` works immediately without network access.

**Without Nix (`venv` + `pip`):**

```bash
python3 -m venv .venv
```

Activate it:

- **Linux / macOS:** `source .venv/bin/activate`
- **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`

Then install the package in editable mode with its development tools (`ruff`, `mypy`, `pytest`):

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

*(If you have `just` installed locally outside Nix, `just install` runs `python -m pip install -e ".[dev]"`.)*

## Git Workflow and Branches

`main` is the single primary branch of the repository.

- **Never work directly on `main`** and never merge changes directly into `main`.
- Always update your local `main` branch from `origin/main` (or `upstream/main` when working from a fork) before starting new work.
- Create a dedicated branch from `main` for each contribution and submit it via a Pull Request targeting `main`.

```bash
git switch main
git pull --ff-only origin main
git switch -c <type>/<short-description>
```

*(When working from a fork, sync from `upstream/main` instead: `git fetch upstream && git switch -c <type>/<short-description> upstream/main`.)*

### Branch Naming Convention

Branch names must be **short, descriptive, lowercase, and hyphen-separated** (`kebab-case`), prefixed with one of the following types:

- `feat/`: new feature
- `fix/`: bug fix
- `docs/`: documentation
- `refactor/`: refactoring without behavior change
- `test/`: tests
- `chore/`: maintenance or configuration
- `ci/`: continuous integration and deployment

Examples:

- `feat/error-model`
- `fix/timeout-validation`
- `docs/update-readme`
- `test/duration-edge-cases`
- `ci/update-python-matrix`

## Commit Convention

Follow [Conventional Commits](https://www.conventionalcommits.org/) using the same type prefixes as branches:

```text
<type>: <short description>
```

Allowed types: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`, `ci:`.

Examples:

- `feat: implement error model and machine error codes`
- `fix: reject non-finite timeout values in config validation`
- `docs: clarify batch retrieval and duration rules`
- `refactor: simplify base URL normalization helper`
- `test: add sub-microsecond duration rejection tests`
- `chore: add Nix flake and justfile`
- `ci: align workflow triggers with main branch`

## Running Checks Before a Pull Request

**With Just (inside `nix develop` or locally):**

```bash
just check        # alias: just c — runs lint + test
just fmt          # format Python (Ruff) and Nix (nixfmt)
just lint         # alias: just l — ruff format --check, ruff check, mypy
just test         # alias: just t — pytest
just build        # alias: just b — build sdist and wheel (--no-isolation)
just format-nix   # alias: just fn — format Nix files
```

You can also run `nix flake check` to validate the flake and execute `just check` in a clean, offline Nix sandbox.

**Without Just:**

```bash
ruff format --check .
ruff check .
mypy
pytest
```

All Pull Requests targeting `main` are automatically verified by GitHub Actions (formatting, linting, strict type checking, and tests across Python 3.11 through 3.15). **GitHub Actions CI remains the final reference** for tool versions and acceptance checks.

## Pull Requests

1. Push your dedicated branch (`git push -u origin <type>/<short-description>`) and open a Pull Request targeting **`main`**.
2. Keep each Pull Request focused on a single logical change so it is straightforward to review.
3. In the PR description:
   - Explain **what** changed and **why**.
   - Link the related issue when one exists (e.g., `Closes #6` or `Refs #6`).
   - Summarize the **checks and tests** you ran locally.
4. All Pull Requests require **code review and passing CI checks** before being merged into `main`.
