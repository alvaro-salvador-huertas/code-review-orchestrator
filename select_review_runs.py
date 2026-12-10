#!/usr/bin/env python3
"""Guarda dos ubicaciones y sus roles a partir de un inventario JSON de revisiones de diff."""

from code_review_orchestrator.saved_reviews import selection as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
