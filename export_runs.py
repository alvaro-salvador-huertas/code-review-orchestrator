"""Exporta documentos v1 del inspector a CSV, sin consultar sus registros."""

import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from code_review_orchestrator.exporting import csv_runs as _implementation

main = _implementation.main
__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
