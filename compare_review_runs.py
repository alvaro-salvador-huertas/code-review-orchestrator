#!/usr/bin/env python3
"""Compara dos informes guardados usando solo los registros y objetos Git locales."""

import sys

from saved_reviews import comparison


if __name__ == "__main__":
    raise SystemExit(comparison.main())

# Los imports históricos acceden al mismo módulo que usa el punto de entrada.
sys.modules[__name__] = comparison
