"""Planificar e inspeccionar una revisión de PR o de dos commits locales y preparar su vista previa."""

from code_review_orchestrator.planning import plan_pr_review as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
