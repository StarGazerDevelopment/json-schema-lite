"""Entry point for ``python -m json_schema_lite``."""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main() or 0)
