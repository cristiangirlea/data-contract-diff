"""Exact-output tests for the JSON format and the diff summary.

A failure here means that programs reading the output may break. Change an
expected value only for a deliberate, documented contract change.
"""

import unittest

from .test_cli import MALFORMED_OUTPUT, run

JSON = ("--format", "json")

DIFF_JSON = r"""{
  "direction": "old producer data -> new consumer schema",
  "findings": [
    {
      "code": "UNSUPPORTED",
      "path": "$.note",
      "reason": "new schema: unsupported keyword \"$ref\"",
      "status": "unknown"
    }
  ],
  "result": "unknown"
}
"""
DIFF_EMPTY_JSON = """\
{
  "direction": "old producer data -> new consumer schema",
  "findings": [],
  "result": "compatible"
}
"""
SUMMARY_JSON = """\
{
  "direction": "old producer data -> new consumer schema",
  "result": "breaking",
  "summary": {
    "breaking": 4,
    "compatible": 1,
    "total": 5,
    "unknown": 0
  }
}
"""
VALIDATE_JSON = """\
{
  "invalid": 2,
  "problems": [
    {
      "code": "TYPE_MISMATCH",
      "line": 2,
      "path": "$.quantity",
      "reason": "expected integer; found non-integer number"
    },
    {
      "code": "ENUM_MISMATCH",
      "line": 2,
      "path": "$.status",
      "reason": "value is not in the enum"
    },
    {
      "code": "REQUIRED_MISSING",
      "line": 3,
      "path": "$.id",
      "reason": "required property is missing"
    },
    {
      "code": "ADDITIONAL_FORBIDDEN",
      "line": 3,
      "path": "$",
      "reason": "1 undeclared property(ies) not allowed"
    }
  ],
  "records": 3,
  "result": "invalid"
}
"""
VALIDATE_UNKNOWN_JSON = r"""{
  "result": "unknown",
  "unsupported": [
    {
      "path": "$.note",
      "reason": "unsupported keyword \"$ref\""
    }
  ]
}
"""


class JsonContractTests(unittest.TestCase):
    def test_diff(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_unknown.json", options=JSON),
            (3, DIFF_JSON, ""),
        )

    def test_diff_without_findings(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v1.json", options=JSON),
            (0, DIFF_EMPTY_JSON, ""),
        )

    def test_validate(self):
        self.assertEqual(
            run("validate", "order_v1.json", "orders.jsonl", options=JSON),
            (1, VALIDATE_JSON, ""),
        )

    def test_validate_with_unsupported_schema(self):
        self.assertEqual(
            run("validate", "order_v2_unknown.json", "orders.jsonl", options=JSON),
            (3, VALIDATE_UNKNOWN_JSON, ""),
        )


class SummaryTests(unittest.TestCase):
    def test_text(self):
        cases = [
            ("order_v1.json", 0, "compatible",
             "0 (breaking: 0, unknown: 0, compatible: 0)"),
            ("order_v2_compatible.json", 0, "compatible",
             "3 (breaking: 0, unknown: 0, compatible: 3)"),
            ("order_v2_breaking.json", 1, "breaking",
             "5 (breaking: 4, unknown: 0, compatible: 1)"),
            ("order_v2_unknown.json", 3, "unknown",
             "1 (breaking: 0, unknown: 1, compatible: 0)"),
        ]
        for new, status, result, counts in cases:
            with self.subTest(new):
                expected = (
                    f"result: {result}\n"
                    "direction: old producer data -> new consumer schema\n"
                    f"findings: {counts}\n"
                )
                self.assertEqual(
                    run("diff", "order_v1.json", new, options=("--summary",)),
                    (status, expected, ""),
                )

    def test_json_has_counts_and_no_findings(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_breaking.json",
                options=("--summary", *JSON)),
            (1, SUMMARY_JSON, ""),
        )

    def test_malformed_schema_prints_no_document(self):
        self.assertEqual(
            run("diff", "order_v1.json", "malformed.json",
                options=("--summary", *JSON)),
            (2, "", MALFORMED_OUTPUT),
        )


if __name__ == "__main__":
    unittest.main()
