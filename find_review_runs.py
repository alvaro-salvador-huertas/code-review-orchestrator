#!/usr/bin/env python3
"""Localiza revisiones de diff guardadas por candidato o inventaría una colección."""

import sys

from saved_reviews import inventory


if __name__ == "__main__":
    raise SystemExit(inventory.main())

# Los imports históricos acceden al mismo módulo que usa el punto de entrada.
sys.modules[__name__] = inventory
