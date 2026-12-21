# json-schema-lite

Zero-dependency **JSON Schema validator subset** (Python 3.8+ stdlib only).
Validates JSON documents against a schema and returns a list of errors with
JSON-path locations. Useful for config files, API payloads, dataset metadata
and test fixtures without installing `jsonschema`.

## Usage

```python
from json_schema_lite import validate, ValidationError

schema = {
    "type": "object",
    "required": ["name", "lr"],
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "lr": {"type": "number", "minimum": 0, "exclusiveMaximum": 1},
        "tags": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
    },
    "additionalProperties": False,
}
errors = validate({"name": "run", "lr": 0.001}, schema)   # []
errors = validate({"name": "", "lr": 5, "extra": 1}, schema)
# ["$.lr: 5 > exclusiveMaximum 1",
#  "$.name: length 0 < minLength 1",
#  "$: additional property 'extra' is not allowed"]
```

CLI:

```bash
python -m json_schema_lite --schema schema.json --document data.json
python -m json_schema_lite --schema schema.json --document data.json --json
# exit 0 valid, 1 invalid, 2 usage/parse error
```

## Supported keywords

- `type` (string or list): `object`, `array`, `string`, `number`, `integer`,
  `boolean`, `null`
- `required`, `properties`, `additionalProperties` (bool or schema),
  `minProperties`, `maxProperties`
- `items` (schema or list of schemas for tuple validation),
  `minItems`, `maxItems`, `uniqueItems`
- `minLength`, `maxLength`, `pattern` (ECMA-ish regex via Python `re`)
- `enum`, `const`
- `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`
- `anyOf`, `allOf`, `oneOf`, `not`
- `$defs` + `$ref` (local refs like `#/$defs/point` — resolved via JSON pointer)

Unknown keywords are ignored (per JSON Schema semantics), so schemas using
newer/unsupported keywords don't crash — but those keywords aren't enforced
(see scope).

## Honest scope

- Not a complete Draft 2020-12 implementation: no `$id`/remote `$ref`
  resolution, no `if/then/else`, `patternProperties`, `dependentRequired`,
  `propertyNames`, `contains`, `unevaluated*`, `format` assertion, or
  `$dynamicRef`. `uniqueItems`/`enum` use Python `==` (so `1 == True` caveat
  is handled by type-aware deep equality).
- `pattern` uses Python `re` (not anchored; use `^...$` to anchor).
- Boolean schemas (`true`/`false`) are supported anywhere a schema is allowed,
  including the top level (`validate(anything, True)` is valid; `False` rejects
  everything). The CLI's `--schema` file must still contain a JSON object.
- `multipleOf` uses floating tolerance instead of exact decimal arithmetic.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests cover each keyword, nested paths, tuple items, combinators, `$ref`,
type edge cases (`True` is not an integer; `1.0` counts as integer),
uniqueItems with type-aware equality, and CLI exit codes.

## License

MIT
