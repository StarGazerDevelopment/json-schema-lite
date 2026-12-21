"""CLI for json-schema-lite (stdlib only)."""
from __future__ import annotations

import argparse
import json
import sys

from json_schema_lite.validator import ValidationError, validate


def _load_json(path, label):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except OSError as exc:
        raise ValidationError(f"cannot read {label} file: {exc}")
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid JSON in {label} file: {exc.msg} (line {exc.lineno})")


def build_parser():
    parser = argparse.ArgumentParser(prog="json-schema-lite", description="Validate JSON documents against a JSON Schema subset.")
    parser.add_argument("--schema", required=True)
    parser.add_argument("--document", required=True)
    parser.add_argument("--json", action="store_true", help="Print errors as JSON")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        schema = _load_json(args.schema, "schema")
        document = _load_json(args.document, "document")
        errors = validate(document, schema)
        if args.json:
            print(json.dumps({"valid": not errors, "error_count": len(errors), "errors": errors}, indent=2))
        elif errors:
            print(f"invalid: {len(errors)} error(s)")
            for error in errors:
                print(f"  {error}")
        else:
            print("valid")
        return 0 if not errors else 1
    except ValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
