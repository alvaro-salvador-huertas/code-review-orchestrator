#!/usr/bin/env python3
"""Localiza revisiones de diff guardadas por candidato o inventaría una colección."""

from saved_reviews import inventory as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
