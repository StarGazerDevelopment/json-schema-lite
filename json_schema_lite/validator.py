"""JSON Schema subset validator (stdlib only)."""
from __future__ import annotations

import json
import math
import re


class ValidationError(ValueError):
    pass


def _type_name(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _is_type(value, expected):
    actual = _type_name(value)
    if expected == "number":
        return actual in ("number", "integer")
    if expected == "integer":
        return actual == "integer" or (isinstance(value, float) and value.is_integer())
    return actual == expected


def _deep_equal(a, b):
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(_deep_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_deep_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return a == b
    return type(a) is type(b) and a == b


def _resolve_ref(root, ref):
    if not isinstance(ref, str) or not ref.startswith("#"):
        raise ValidationError(f"unsupported $ref {ref!r} (only local '#' pointers are supported)")
    node = root
    path = ref[1:]
    if path in ("", "/"):
        return node
    if not path.startswith("/"):
        raise ValidationError(f"invalid $ref {ref!r}")
    for part in path.lstrip("/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            raise ValidationError(f"cannot resolve $ref {ref!r}")
    return node


class _Validator:
    def __init__(self, root):
        self.root = root

    def validate(self, value, schema, path="$", depth=0):
        if depth > 100:
            raise ValidationError("schema nesting too deep (possible $ref cycle)")
        if schema is True:
            return []
        if schema is False:
            return [f"{path}: schema is false, no value is allowed"]
        if not isinstance(schema, dict):
            raise ValidationError(f"invalid schema at {path}: expected object or boolean")
        if "$ref" in schema:
            target = _resolve_ref(self.root, schema["$ref"])
            errors = self.validate(value, target, path, depth + 1)
            # sibling keywords still apply in 2020-12
            rest = {k: v for k, v in schema.items() if k != "$ref"}
            if rest:
                errors.extend(self.validate(value, rest, path, depth + 1))
            return errors
        errors = []
        if "type" in schema:
            expected = schema["type"]
            allowed = expected if isinstance(expected, list) else [expected]
            if not isinstance(expected, (str, list)):
                raise ValidationError(f"invalid 'type' at {path}")
            if not any(_is_type(value, item) for item in allowed):
                errors.append(f"{path}: expected type {'|'.join(allowed)}, got {_type_name(value)}")
                return errors  # further checks are meaningless for the wrong type

        if "enum" in schema:
            if not isinstance(schema["enum"], list):
                raise ValidationError(f"'enum' at {path} must be a list")
            if not any(_deep_equal(value, option) for option in schema["enum"]):
                errors.append(f"{path}: {json.dumps(value)} is not one of {json.dumps(schema['enum'])}")
        if "const" in schema:
            if not _deep_equal(value, schema["const"]):
                errors.append(f"{path}: {json.dumps(value)} != const {json.dumps(schema['const'])}")

        if isinstance(value, str):
            errors.extend(self._validate_string(value, schema, path))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            errors.extend(self._validate_number(value, schema, path))
        if isinstance(value, list):
            errors.extend(self._validate_array(value, schema, path, depth))
        if isinstance(value, dict):
            errors.extend(self._validate_object(value, schema, path, depth))

        if "allOf" in schema:
            for sub in schema["allOf"]:
                errors.extend(self.validate(value, sub, path, depth + 1))
        if "anyOf" in schema:
            if not any(not self.validate(value, sub, path, depth + 1) for sub in schema["anyOf"]):
                errors.append(f"{path}: value does not match any schema in anyOf")
        if "oneOf" in schema:
            matches = sum(1 for sub in schema["oneOf"] if not self.validate(value, sub, path, depth + 1))
            if matches != 1:
                errors.append(f"{path}: value matches {matches} schemas in oneOf (expected exactly 1)")
        if "not" in schema:
            if not self.validate(value, schema["not"], path, depth + 1):
                errors.append(f"{path}: value must not match the 'not' schema")
        return errors

    def _validate_string(self, value, schema, path):
        errors = []
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: length {len(value)} < minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: length {len(value)} > maxLength {schema['maxLength']}")
        if "pattern" in schema:
            try:
                if re.search(schema["pattern"], value) is None:
                    errors.append(f"{path}: does not match pattern {schema['pattern']!r}")
            except re.error as exc:
                raise ValidationError(f"invalid regex in 'pattern': {exc}")
        return errors

    def _validate_number(self, value, schema, path):
        errors = []
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: {value} > maximum {schema['maximum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: {value} <= exclusiveMinimum {schema['exclusiveMinimum']}")
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            errors.append(f"{path}: {value} >= exclusiveMaximum {schema['exclusiveMaximum']}")
        if "multipleOf" in schema:
            divisor = schema["multipleOf"]
            if divisor == 0:
                raise ValidationError("'multipleOf' must not be 0")
            quotient = value / divisor
            if abs(quotient - round(quotient)) > 1e-9:
                errors.append(f"{path}: {value} is not a multiple of {divisor}")
        return errors

    def _validate_array(self, value, schema, path, depth):
        errors = []
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: {len(value)} items < minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: {len(value)} items > maxItems {schema['maxItems']}")
        if schema.get("uniqueItems"):
            for i in range(len(value)):
                for j in range(i + 1, len(value)):
                    if _deep_equal(value[i], value[j]):
                        errors.append(f"{path}: items {i} and {j} are equal (uniqueItems)")
                        break
                else:
                    continue
                break
        items = schema.get("items")
        if isinstance(items, (dict, bool)):
            for index, item in enumerate(value):
                errors.extend(self.validate(item, items, f"{path}[{index}]", depth + 1))
        elif isinstance(items, list):
            for index, (item, item_schema) in enumerate(zip(value, items)):
                errors.extend(self.validate(item, item_schema, f"{path}[{index}]", depth + 1))
        return errors

    def _validate_object(self, value, schema, path, depth):
        errors = []
        required = schema.get("required", [])
        if not isinstance(required, list):
            raise ValidationError("'required' must be a list")
        for key in required:
            if key not in value:
                errors.append(f"{path}: missing required property {key!r}")
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            errors.append(f"{path}: {len(value)} properties < minProperties {schema['minProperties']}")
        if "maxProperties" in schema and len(value) > schema["maxProperties"]:
            errors.append(f"{path}: {len(value)} properties > maxProperties {schema['maxProperties']}")
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            raise ValidationError("'properties' must be an object")
        pattern_props = schema.get("patternProperties", {})
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            child_path = f"{path}.{key}" if isinstance(key, str) else f"{path}[{key!r}]"
            matched = False
            if key in properties:
                matched = True
                errors.extend(self.validate(item, properties[key], child_path, depth + 1))
            for pattern, sub_schema in pattern_props.items():
                if re.search(pattern, key):
                    matched = True
                    errors.extend(self.validate(item, sub_schema, child_path, depth + 1))
            if not matched and additional is not True:
                if additional is False:
                    errors.append(f"{path}: additional property {key!r} is not allowed")
                else:
                    errors.extend(self.validate(item, additional, child_path, depth + 1))
        return errors


def validate(value, schema, path="$"):
    """Return a list of human-readable error strings; empty means valid."""
    if isinstance(schema, bool):
        return _Validator(schema).validate(value, schema, path)
    if not isinstance(schema, dict):
        raise ValidationError("top-level schema must be an object or boolean")
    return _Validator(schema).validate(value, schema, path)
