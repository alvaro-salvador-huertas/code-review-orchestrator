"""Consulta un registro general del orquestador sin ejecutar sus materiales."""

import sys

sys.dont_write_bytecode = True

from code_review_orchestrator.inspection import run as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
