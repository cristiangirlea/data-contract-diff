import json
import unittest

from data_contract_diff.schema import (
    InputError,
    MAX_DEPTH,
    child_path,
    iter_unsupported,
    load_json,
    parse_schema,
)


class LoadJsonTests(unittest.TestCase):
    def test_rejects_non_strict_json(self):
        cases = {
            "truncated": b'{"a": ',
            "duplicate key": b'{"a": 1, "a": 2}',
            "NaN": b'{"a": NaN}',
            "Infinity": b"[Infinity]",
            "bad UTF-8": b'"\xff"',
            "empty": b"",
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(InputError):
                load_json(data)

    def test_accepts_utf8_bom(self):
        self.assertEqual(load_json(b'\xef\xbb\xbf{"a": 1}'), {"a": 1})


class ParseSchemaTests(unittest.TestCase):
    def test_malformed_schemas_are_rejected(self):
        cases = [
            [],
            "string",
            None,
            {"type": "strng"},
            {"type": []},
            {"type": 1},
            {"type": ["string", "string"]},
            {"enum": "a"},
            {"enum": []},
            {"required": "id"},
            {"required": [1]},
            {"required": ["id", "id"]},
            {"properties": []},
            {"properties": {"a": 1}},
            {"additionalProperties": "no"},
        ]
        for raw in cases:
            with self.subTest(json.dumps(raw)), self.assertRaises(InputError):
                parse_schema(raw)

    def test_malformed_child_is_found_below_unsupported_parent(self):
        with self.assertRaises(InputError):
            parse_schema({"allOf": [], "properties": {"a": {"type": "strng"}}})

    def test_excessive_nesting_is_rejected(self):
        raw = {}
        for _ in range(MAX_DEPTH + 1):
            raw = {"properties": {"a": raw}}
        with self.assertRaises(InputError):
            parse_schema(raw)

    def test_unsupported_constructs_are_recorded(self):
        cases = [
            True,
            {"$ref": "https://example.invalid/schema.json"},
            {"pattern": "x"},
            {"nullable": True},
            {"type": "array"},
            {"enum": [[1]]},
            {"additionalProperties": {"type": "string"}},
        ]
        for raw in cases:
            with self.subTest(json.dumps(raw)):
                self.assertEqual(len(list(iter_unsupported(parse_schema(raw)))), 1)

    def test_annotations_are_ignored(self):
        schema = parse_schema({"title": "t", "description": "d", "default": 1})
        self.assertEqual(schema, parse_schema({}))

    def test_paths_quote_unusual_names_in_ascii(self):
        self.assertEqual(child_path("$", "plain_1"), "$.plain_1")
        self.assertEqual(child_path("$", "a.b"), '$["a.b"]')
        self.assertEqual(child_path("$", "\u00e9\n"), '$["\\u00e9\\n"]')


if __name__ == "__main__":
    unittest.main()
