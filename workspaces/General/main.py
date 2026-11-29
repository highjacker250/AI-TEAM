"""Main module for the General project workspace.

This is a small, dependency-free module intended as the entry point for the
project. Unit tests for its public functions live in ``tests/test_main.py``.
"""

from __future__ import annotations

import sys


def add(a: float, b: float) -> float:
    """Return the sum of two numbers."""
    return a + b


def greet(name: str = "World") -> str:
    """Return a greeting for *name*, raising ValueError when it is blank."""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("name must not be blank")
    return f"Hello, {cleaned}!"


def normalize_text(text: str) -> str:
    """Lowercase *text* and collapse runs of whitespace into single spaces."""
    return " ".join(text.split()).lower()


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: print a greeting and return an exit code."""
    args = sys.argv[1:] if argv is None else list(argv)
    name = args[0] if args else "World"
    try:
        print(greet(name))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
