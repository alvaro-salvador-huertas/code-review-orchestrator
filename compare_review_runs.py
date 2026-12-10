#!/usr/bin/env python3
"""Compara dos informes guardados usando solo los registros y objetos Git locales."""

from code_review_orchestrator.saved_reviews import comparison as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
