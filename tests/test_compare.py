import json
import unittest

from data_contract_diff.compare import compare, overall
from data_contract_diff.schema import load_json, parse_schema


def diff(old, new):
    """Return (overall result, [(path, status, code), ...])."""
    findings = compare(*(
        parse_schema(load_json(json.dumps(raw).encode())) for raw in (old, new)
    ))
    return overall(findings), [(f.path, f.status, f.code) for f in findings]


def closed(properties, required=()):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(required),
    }


class PropertyTests(unittest.TestCase):
    def test_identical_schemas_are_compatible(self):
        schema = closed({"a": {"type": "string"}}, ["a"])
        self.assertEqual(diff(schema, schema), ("compatible", []))

    def test_optional_key_added_to_closed_schema_is_compatible(self):
        self.assertEqual(
            diff(closed({}), closed({"a": {"type": "string"}})),
            ("compatible", [("$.a", "compatible", "PROPERTY_ADDED")]),
        )

    def test_optional_typed_key_added_to_open_schema_is_breaking(self):
        new = {"type": "object", "properties": {"a": {"type": "string"}}}
        expected = ("breaking", [("$.a", "breaking", "OPEN_PROPERTY_CONSTRAINED")])
        # An omitted additionalProperties means true, as in JSON Schema.
        for old in ({"type": "object"},
                    {"type": "object", "additionalProperties": True}):
            with self.subTest(json.dumps(old)):
                self.assertEqual(diff(old, new), expected)

    def test_optional_unrestricted_key_added_to_open_schema_is_compatible(self):
        self.assertEqual(
            diff({"type": "object"}, {"type": "object", "properties": {"a": {}}}),
            ("compatible", [("$.a", "compatible", "PROPERTY_ADDED")]),
        )

    def test_new_required_key_is_breaking(self):
        self.assertEqual(
            diff(closed({}), closed({"a": {"type": "string"}}, ["a"])),
            ("breaking", [("$.a", "breaking", "REQUIRED_ADDED")]),
        )

    def test_optional_key_becoming_required_is_breaking(self):
        properties = {"a": {"type": "string"}}
        self.assertEqual(
            diff(closed(properties), closed(properties, ["a"])),
            ("breaking", [("$.a", "breaking", "REQUIRED_ADDED")]),
        )

    def test_required_key_becoming_optional_is_compatible(self):
        properties = {"a": {"type": "string"}}
        self.assertEqual(
            diff(closed(properties, ["a"]), closed(properties)),
            ("compatible", [("$.a", "compatible", "REQUIRED_REMOVED")]),
        )

    def test_removed_key_depends_on_additional_properties(self):
        old = closed({"a": {"type": "string"}})
        self.assertEqual(
            diff(old, closed({})),
            ("breaking", [("$.a", "breaking", "PROPERTY_FORBIDDEN")]),
        )
        self.assertEqual(
            diff(old, {"type": "object"}),
            ("compatible", [
                ("$", "compatible", "ADDITIONAL_ALLOWED"),
                ("$.a", "compatible", "PROPERTY_UNDECLARED"),
            ]),
        )

    def test_closing_an_open_object_is_breaking(self):
        self.assertEqual(
            diff({"type": "object"}, closed({})),
            ("breaking", [("$", "breaking", "ADDITIONAL_FORBIDDEN")]),
        )

    def test_nested_objects_are_compared(self):
        old = closed({"a": closed({"b": {"type": "string"}})})
        new = closed({"a": closed({"b": {"type": "boolean"}})})
        self.assertEqual(
            diff(old, new),
            ("breaking", [
                ("$.a.b", "breaking", "TYPE_NARROWED"),
                ("$.a.b", "compatible", "TYPE_WIDENED"),
            ]),
        )


class TypeTests(unittest.TestCase):
    def test_integer_and_number(self):
        self.assertEqual(
            diff({"type": "integer"}, {"type": "number"}),
            ("compatible", [("$", "compatible", "TYPE_WIDENED")]),
        )
        self.assertEqual(
            diff({"type": "number"}, {"type": "integer"}),
            ("breaking", [("$", "breaking", "TYPE_NARROWED")]),
        )

    def test_nullability(self):
        plain, nullable = {"type": "string"}, {"type": ["string", "null"]}
        self.assertEqual(
            diff(nullable, plain),
            ("breaking", [("$", "breaking", "NULL_DISALLOWED")]),
        )
        self.assertEqual(
            diff(plain, nullable),
            ("compatible", [("$", "compatible", "NULL_ALLOWED")]),
        )

    def test_adding_a_type_to_an_untyped_schema_is_breaking(self):
        self.assertEqual(diff({}, {"type": "string"})[0], "breaking")
        self.assertEqual(diff({"type": "string"}, {})[0], "compatible")


class EnumTests(unittest.TestCase):
    def test_narrowing_and_widening(self):
        small, large = {"enum": ["a"]}, {"enum": ["a", "b"]}
        self.assertEqual(
            diff(large, small),
            ("breaking", [("$", "breaking", "ENUM_NARROWED")]),
        )
        self.assertEqual(
            diff(small, large),
            ("compatible", [("$", "compatible", "ENUM_WIDENED")]),
        )

    def test_adding_and_removing_an_enum(self):
        free, limited = {"type": "string"}, {"type": "string", "enum": ["a"]}
        self.assertEqual(
            diff(free, limited), ("breaking", [("$", "breaking", "ENUM_ADDED")])
        )
        self.assertEqual(
            diff(limited, free),
            ("compatible", [("$", "compatible", "ENUM_REMOVED")]),
        )

    def test_null_must_be_listed_in_the_enum(self):
        old = {"type": ["string", "null"], "enum": ["a", None]}
        new = {"type": ["string", "null"], "enum": ["a"]}
        self.assertEqual(
            diff(old, new), ("breaking", [("$", "breaking", "ENUM_NARROWED")])
        )

    def test_enum_covering_a_finite_type_is_compatible(self):
        self.assertEqual(
            diff({"type": "boolean"}, {"enum": [True, False]}), ("compatible", [])
        )

    def test_finite_types_equal_their_covering_enums_in_both_directions(self):
        cases = [
            ({"type": "boolean"}, {"enum": [True, False]}),
            ({"type": "boolean"}, {"type": "boolean", "enum": [False, True]}),
            ({"type": "null"}, {"enum": [None]}),
            ({"type": ["boolean", "null"]}, {"enum": [None, True, False]}),
        ]
        for typed, listed in cases:
            with self.subTest(json.dumps([typed, listed])):
                self.assertEqual(diff(typed, listed), ("compatible", []))
                self.assertEqual(diff(listed, typed), ("compatible", []))

    def test_removing_an_enum_that_does_not_cover_the_new_types_is_reported(self):
        removed = ("$", "compatible", "ENUM_REMOVED")
        both = ["boolean", "string"]
        cases = [
            ({"enum": [True]}, {"type": "boolean"}, [removed]),
            ({"type": both, "enum": [True, False, "a"]}, {"type": both}, [removed]),
            ({"enum": [True, False]}, {"type": ["boolean", "null"]},
             [removed, ("$", "compatible", "NULL_ALLOWED")]),
            ({"enum": [True, False]}, {"type": both},
             [removed, ("$", "compatible", "TYPE_WIDENED")]),
        ]
        for old, new, findings in cases:
            with self.subTest(json.dumps([old, new])):
                self.assertEqual(diff(old, new), ("compatible", findings))

    def test_narrowing_to_a_covered_type_reports_only_the_narrowing(self):
        self.assertEqual(
            diff({"enum": [True, False, None]}, {"type": "boolean"}),
            ("breaking", [("$", "breaking", "NULL_DISALLOWED")]),
        )

    def test_numeric_and_boolean_values_are_distinguished(self):
        self.assertEqual(diff({"enum": [1]}, {"enum": [1.0]}), ("compatible", []))
        self.assertEqual(diff({"enum": [1]}, {"enum": [True]})[0], "breaking")

    def test_enum_values_excluded_by_type_are_not_counted(self):
        old = {"type": "string", "enum": ["a", 1]}
        self.assertEqual(diff(old, {"enum": ["a"]}), ("compatible", []))


class UnknownTests(unittest.TestCase):
    def test_ref_is_unknown_on_either_side(self):
        ref = {"$ref": "#/$defs/a"}
        expected = ("unknown", [("$.a", "unknown", "UNSUPPORTED")])
        plain = closed({"a": {"type": "string"}})
        self.assertEqual(diff(closed({"a": ref}), plain), expected)
        self.assertEqual(diff(plain, closed({"a": ref})), expected)

    def test_identical_unsupported_schemas_are_still_unknown(self):
        schema = {"type": "string", "pattern": "x"}
        result, findings = diff(schema, schema)
        self.assertEqual(result, "unknown")
        self.assertEqual(len(findings), 2)

    def test_covering_enum_does_not_hide_an_unsupported_keyword(self):
        listed = {"enum": [True, False], "not": {}}
        self.assertEqual(
            diff(listed, {"type": "boolean"}),
            ("unknown", [("$", "unknown", "UNSUPPORTED")]),
        )

    def test_breaking_takes_precedence_over_unknown(self):
        old = closed({"a": {"type": "string"}, "b": {"type": "string"}})
        new = closed({"a": {"$ref": "#"}, "b": {"type": "integer"}})
        result, findings = diff(old, new)
        self.assertEqual(result, "breaking")
        self.assertIn(("$.a", "unknown", "UNSUPPORTED"), findings)


class OrderTests(unittest.TestCase):
    def test_findings_do_not_depend_on_input_order(self):
        first = closed({"b": {"enum": ["x", "y"]}, "a": {"type": "string"}})
        second = closed({"a": {"type": "string"}, "b": {"enum": ["y", "x"]}})
        new = closed({}, ["d", "c"])
        self.assertEqual(diff(first, new), diff(second, new))
        self.assertEqual(
            [path for path, _, _ in diff(first, new)[1]],
            ["$.a", "$.b", "$.c", "$.d"],
        )


if __name__ == "__main__":
    unittest.main()
