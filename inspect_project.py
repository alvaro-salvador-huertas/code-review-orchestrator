"""Consulta exclusivamente resultado.json de una orquestación de proyectos."""

from code_review_orchestrator.inspection import project as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
