"""Preparación local de borradores; no invoca procesos ni autoriza el motor."""

from code_review_orchestrator.planning import prepare_project as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
