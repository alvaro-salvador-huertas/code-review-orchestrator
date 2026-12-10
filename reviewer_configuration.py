"""Compatibility import for the historical diff reviewer."""

from code_review_orchestrator.diff_review import reviewer_configuration as _implementation

__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name):
    return getattr(_implementation, name)
