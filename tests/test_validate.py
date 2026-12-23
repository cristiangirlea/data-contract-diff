import unittest

from data_contract_diff.schema import parse_schema
from data_contract_diff.validate import validate_lines


def codes(schema, *lines):
    records, problems = validate_lines(parse_schema(schema), lines)
    return records, [(p.line, p.path, p.code) for p in problems]


class ValidateTests(unittest.TestCase):
    def test_blank_lines_are_skipped_but_still_numbered(self):
        self.assertEqual(
            codes({"type": "string"}, b'"a"\n', b"\n", b"1\n"),
            (2, [(3, "$", "TYPE_MISMATCH")]),
        )

    def test_invalid_json_is_an_invalid_record(self):
        self.assertEqual(
            codes({}, b"{\n", b'{"a": 1, "a": 2}\n', b"{}"),
            (3, [(1, "$", "INVALID_JSON"), (2, "$", "INVALID_JSON")]),
        )

    def test_integral_number_is_an_integer_but_boolean_is_not(self):
        self.assertEqual(
            codes({"type": "integer"}, b"1.0", b"true", b"1.5"),
            (3, [(2, "$", "TYPE_MISMATCH"), (3, "$", "TYPE_MISMATCH")]),
        )

    def test_containers_never_match_an_enum(self):
        self.assertEqual(
            codes({"enum": ["a", None]}, b'"a"', b"null", b"{}", b"[]"),
            (4, [(3, "$", "ENUM_MISMATCH"), (4, "$", "ENUM_MISMATCH")]),
        )

    def test_nested_paths(self):
        schema = {"properties": {"a": {"type": "object", "required": ["b"]}}}
        self.assertEqual(
            codes(schema, b'{"a": {}}'),
            (1, [(1, "$.a.b", "REQUIRED_MISSING")]),
        )


if __name__ == "__main__":
    unittest.main()
