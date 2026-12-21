import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from json_schema_lite.cli import main
from json_schema_lite.validator import ValidationError, validate

SCHEMA = {
    "type": "object",
    "required": ["name", "lr"],
    "properties": {
        "name": {"type": "string", "minLength": 1, "maxLength": 10},
        "lr": {"type": "number", "minimum": 0, "exclusiveMaximum": 1},
        "epochs": {"type": "integer", "minimum": 1},
        "precision": {"enum": ["fp32", "bf16", "fp16"]},
        "tags": {"type": "array", "items": {"type": "string"}, "uniqueItems": True, "maxItems": 3},
        "meta": {"type": "object", "additionalProperties": {"type": "integer"}},
        "flag": {"type": ["boolean", "null"]},
    },
    "additionalProperties": False,
}


class TestTypes(unittest.TestCase):
    def test_valid_document(self):
        doc = {"name": "run", "lr": 0.01, "epochs": 3, "precision": "bf16", "tags": ["a", "b"],
               "meta": {"a": 1}, "flag": None}
        self.assertEqual(validate(doc, SCHEMA), [])

    def test_type_checks_and_bool_not_int(self):
        errors = validate({"name": "x", "lr": True}, {"type": "object", "properties": {
            "name": {"type": "string"}, "lr": {"type": "number"}}})
        self.assertTrue(any("lr" in e and "expected type number, got boolean" in e for e in errors), errors)
        self.assertEqual(validate(True, {"type": "boolean"}), [])
        errors = validate(True, {"type": "integer"})
        self.assertTrue(any("expected type integer" in e for e in errors))
        self.assertEqual(validate(1.0, {"type": "integer"}), [])  # integral float accepted as integer
        self.assertEqual(validate(None, {"type": "null"}), [])
        errors = validate(5, {"type": ["string", "null"]})
        self.assertIn("expected type string|null, got integer", errors[0])

    def test_required_and_additional(self):
        errors = validate({"lr": 0.1, "extra": 1}, SCHEMA)
        text = "\n".join(errors)
        self.assertIn("missing required property 'name'", text)
        self.assertIn("additional property 'extra' is not allowed", text)

    def test_string_constraints(self):
        errors = validate({"name": "", "lr": 0.1}, SCHEMA)
        self.assertTrue(any("minLength 1" in e for e in errors))
        errors = validate({"name": "x" * 11, "lr": 0.1}, SCHEMA)
        self.assertTrue(any("maxLength 10" in e for e in errors))
        self.assertEqual(validate("abc123", {"type": "string", "pattern": "^[a-z]+[0-9]+$"}), [])
        errors = validate("ABC", {"type": "string", "pattern": "^[a-z]+$"})
        self.assertTrue(any("pattern" in e for e in errors))
        with self.assertRaises(ValidationError):
            validate("x", {"type": "string", "pattern": "("})

    def test_number_constraints(self):
        errors = validate({"name": "x", "lr": 1.0, "epochs": 0}, SCHEMA)
        text = "\n".join(errors)
        self.assertIn("exclusiveMaximum 1", text)
        self.assertIn("epochs: 0 < minimum 1", text)
        self.assertEqual(validate(5, {"type": "integer", "multipleOf": 5}), [])
        errors = validate(7, {"type": "integer", "multipleOf": 5})
        self.assertTrue(any("not a multiple of 5" in e for e in errors))
        self.assertEqual(validate(0.1 + 0.2, {"type": "number", "multipleOf": 0.1}), [])
        self.assertEqual(validate(5, {"type": "number", "exclusiveMinimum": 4.9}), [])
        errors = validate(5, {"type": "number", "exclusiveMinimum": 5})
        self.assertTrue(any("exclusiveMinimum" in e for e in errors))
        with self.assertRaises(ValidationError):
            validate(5, {"type": "number", "multipleOf": 0})

    def test_enum_const(self):
        errors = validate({"name": "x", "lr": 0.1, "precision": "int8"}, SCHEMA)
        self.assertTrue(any("precision" in e and "is not one of" in e for e in errors))
        self.assertEqual(validate({"a": 1}, {"const": {"a": 1}}), [])
        errors = validate({"a": 1, "b": 2}, {"const": {"a": 1}})
        self.assertTrue(any("const" in e for e in errors))
        # type-aware enum: 1 must not equal True
        errors = validate(True, {"enum": [1, 2]})
        self.assertTrue(errors)

    def test_array_constraints(self):
        errors = validate({"name": "x", "lr": 0.1, "tags": ["a", "a"]}, SCHEMA)
        self.assertTrue(any("uniqueItems" in e for e in errors))
        errors = validate({"name": "x", "lr": 0.1, "tags": ["a", "b", "c", "d"]}, SCHEMA)
        self.assertTrue(any("maxItems 3" in e for e in errors))
        errors = validate({"name": "x", "lr": 0.1, "tags": [1]}, SCHEMA)
        self.assertTrue(any("tags[0]" in e for e in errors))
        self.assertEqual(validate([1, "a"], {"type": "array", "items": [{"type": "integer"}, {"type": "string"}]}), [])
        errors = validate([1, 2], {"type": "array", "items": [{"type": "integer"}, {"type": "string"}]})
        self.assertTrue(any("[1]" in e for e in errors))
        errors = validate([], {"type": "array", "minItems": 1})
        self.assertTrue(any("minItems 1" in e for e in errors))

    def test_object_extras(self):
        self.assertEqual(validate({"a": 1}, {"type": "object", "additionalProperties": {"type": "integer"}}), [])
        errors = validate({"a": "x"}, {"type": "object", "additionalProperties": {"type": "integer"}})
        self.assertTrue(any("$a" in e or ".a" in e for e in errors), errors)
        errors = validate({"a": 1, "b": 2}, {"type": "object", "maxProperties": 1})
        self.assertTrue(any("maxProperties 1" in e for e in errors))
        errors = validate({}, {"type": "object", "minProperties": 1})
        self.assertTrue(any("minProperties 1" in e for e in errors))

    def test_nested_paths(self):
        schema = {"type": "object", "properties": {"items": {"type": "array", "items": {
            "type": "object", "properties": {"n": {"type": "integer", "minimum": 0}}}}}}
        errors = validate({"items": [{"n": 1}, {"n": -3}]}, schema)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("$.items[1].n:"), errors)

    def test_combinators(self):
        self.assertEqual(validate(5, {"anyOf": [{"type": "string"}, {"type": "integer"}]}), [])
        errors = validate(True, {"anyOf": [{"type": "string"}, {"type": "integer"}]})
        self.assertTrue(any("anyOf" in e for e in errors))
        errors = validate(5, {"oneOf": [{"type": "integer"}, {"minimum": 0}]})
        self.assertTrue(any("matches 2 schemas in oneOf" in e for e in errors))
        self.assertEqual(validate(5, {"oneOf": [{"type": "string"}, {"type": "integer"}]}), [])
        errors = validate(5, {"allOf": [{"type": "integer"}, {"minimum": 10}]})
        self.assertTrue(any("minimum 10" in e for e in errors))
        errors = validate("x", {"not": {"type": "string"}})
        self.assertTrue(any("must not match" in e for e in errors))
        self.assertEqual(validate(5, {"not": {"type": "string"}}), [])

    def test_boolean_schemas(self):
        self.assertEqual(validate("anything", True), [])
        errors = validate("anything", {"type": "string", "not": False})
        self.assertEqual(errors, [])
        self.assertEqual(validate([1, 2], {"type": "array", "items": True}), [])
        errors = validate([1], {"type": "array", "items": False})
        self.assertTrue(any("schema is false" in e for e in errors))

    def test_ref_and_defs(self):
        schema = {
            "type": "object",
            "properties": {"p": {"$ref": "#/$defs/point"}},
            "$defs": {
                "point": {
                    "type": "object",
                    "required": ["x", "y"],
                    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
                    "additionalProperties": False,
                }
            },
        }
        self.assertEqual(validate({"p": {"x": 1, "y": 2}}, schema), [])
        errors = validate({"p": {"x": 1}}, schema)
        self.assertTrue(any("missing required property 'y'" in e for e in errors))
        with self.assertRaises(ValidationError):
            validate(1, {"$ref": "#/$defs/missing", "$defs": {}})
        with self.assertRaises(ValidationError):
            validate(1, {"$ref": "http://example.com/schema.json"})

    def test_pattern_properties(self):
        schema = {"type": "object", "patternProperties": {"^x-": {"type": "integer"}}}
        self.assertEqual(validate({"x-num": 1}, schema), [])
        errors = validate({"x-num": "nope"}, schema)
        self.assertTrue(any("x-num" in e for e in errors))

    def test_invalid_schema(self):
        with self.assertRaises(ValidationError):
            validate(1, [1, 2])


class TestCli(unittest.TestCase):
    def test_cli_valid_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            schema_path = os.path.join(tmp, "schema.json")
            doc_path = os.path.join(tmp, "doc.json")
            with open(schema_path, "w", encoding="utf-8") as fh:
                json.dump(SCHEMA, fh)
            with open(doc_path, "w", encoding="utf-8") as fh:
                json.dump({"name": "run", "lr": 0.001}, fh)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--schema", schema_path, "--document", doc_path])
            self.assertEqual(rc, 0)
            self.assertEqual(buf.getvalue().strip(), "valid")

            with open(doc_path, "w", encoding="utf-8") as fh:
                json.dump({"name": "", "lr": 2}, fh)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--schema", schema_path, "--document", doc_path, "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["valid"])
            self.assertGreaterEqual(payload["error_count"], 2)
            self.assertTrue(payload["errors"])

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--schema", schema_path, "--document", doc_path])
            self.assertEqual(rc, 1)
            self.assertIn("invalid:", buf.getvalue())

    def test_cli_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = os.path.join(tmp, "s.json")
            with open(good, "w", encoding="utf-8") as fh:
                fh.write("{}")
            bad = os.path.join(tmp, "bad.json")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write("{nope")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--schema", bad, "--document", good]), 2)
                self.assertEqual(main(["--schema", good, "--document", bad]), 2)
                self.assertEqual(main(["--schema", good, "--document", os.path.join(tmp, "missing.json")]), 2)


if __name__ == "__main__":
    unittest.main()
