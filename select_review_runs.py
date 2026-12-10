#!/usr/bin/env python3
"""Guarda dos ubicaciones y sus roles a partir de un inventario JSON de revisiones de diff."""

import sys

from saved_reviews import selection


if __name__ == "__main__":
    raise SystemExit(selection.main())

# Los imports históricos acceden al mismo módulo que usa el punto de entrada.
sys.modules[__name__] = selection
