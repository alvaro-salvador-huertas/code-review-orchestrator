#!/usr/bin/env python3
"""Reconstruye trayectorias de hallazgos entre revisiones locales consecutivas."""

import sys

from saved_reviews import history


if __name__ == "__main__":
    raise SystemExit(history.main())

# Los imports históricos acceden al mismo módulo que usa el punto de entrada.
sys.modules[__name__] = history
