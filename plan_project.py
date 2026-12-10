"""Una planificación de solo lectura; nunca encadena el motor de proyectos."""

from code_review_orchestrator.planning import plan_project as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
