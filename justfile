alias l := lint
alias t := test
alias c := check
alias b := build
alias fn := format-nix

default:
    just --list

# install the package with development dependencies (for non-Nix environments)
install:
    python -m pip install -e ".[dev]"

# format the Python and Nix code
fmt:
    ruff format .
    nixfmt ./*.nix

# check formatting, lint, and static types
lint:
    ruff format --check .
    ruff check .
    python -m mypy

# run the test suite
test:
    python -m pytest

# check formatting, lint, types, and run the tests
check: lint test

# build sdist and wheel distributions
build:
    python -m build --no-isolation

# format the Nix code
format-nix:
    nixfmt ./*.nix
