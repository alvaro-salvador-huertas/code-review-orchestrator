"""Revisión estática de diffs de Python, Java y C++, o de una sola versión de C++."""

from code_review_orchestrator.diff_review import review_diff as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
