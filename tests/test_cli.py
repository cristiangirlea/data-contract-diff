import ast
import contextlib
import io
import json
import unittest
from pathlib import Path

from data_contract_diff.cli import main

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"

# These expected outputs are repeated in README.md; keep the two in step.
COMPATIBLE_OUTPUT = """\
result: compatible
direction: old producer data -> new consumer schema
COMPATIBLE $.coupon [PROPERTY_ADDED] optional property added; the old schema forbids it, so old data cannot contain it
COMPATIBLE $.quantity [TYPE_WIDENED] newly accepted type(s): non-integer number
COMPATIBLE $.status [ENUM_WIDENED] 1 enum value(s) added
"""
BREAKING_OUTPUT = """\
result: breaking
direction: old producer data -> new consumer schema
BREAKING $.currency [REQUIRED_ADDED] property is now required; old data may omit it
BREAKING $.note [NULL_DISALLOWED] null was accepted and is now rejected
BREAKING $.quantity [TYPE_NARROWED] no longer accepted type(s): integer
COMPATIBLE $.quantity [TYPE_WIDENED] newly accepted type(s): string
BREAKING $.status [ENUM_NARROWED] 1 previously accepted enum value(s) now rejected
"""
UNKNOWN_OUTPUT = """\
result: unknown
direction: old producer data -> new consumer schema
UNKNOWN $.note [UNSUPPORTED] new schema: unsupported keyword "$ref"
"""
MALFORMED_OUTPUT = """\
error: new schema: $: 'required' must be an array of strings
"""
VALIDATE_OUTPUT = """\
result: invalid
records: 3, invalid: 2
line 2 $.quantity [TYPE_MISMATCH] expected integer; found non-integer number
line 2 $.status [ENUM_MISMATCH] value is not in the enum
line 3 $.id [REQUIRED_MISSING] required property is missing
line 3 $ [ADDITIONAL_FORBIDDEN] 1 undeclared property(ies) not allowed
"""


def run(command, *names, options=()):
    """Run the CLI on fixture names; return (status, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    argv = [command, *(str(FIXTURES / name) for name in names), *options]
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = main(argv)
    return status, out.getvalue(), err.getvalue()


class DiffCommandTests(unittest.TestCase):
    def test_compatible(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_compatible.json"),
            (0, COMPATIBLE_OUTPUT, ""),
        )

    def test_breaking(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_breaking.json"),
            (1, BREAKING_OUTPUT, ""),
        )

    def test_unknown(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_unknown.json"),
            (3, UNKNOWN_OUTPUT, ""),
        )

    def test_malformed_schema(self):
        self.assertEqual(
            run("diff", "order_v1.json", "malformed.json"),
            (2, "", MALFORMED_OUTPUT),
        )

    def test_missing_file(self):
        status, out, err = run("diff", "order_v1.json", "does_not_exist.json")
        self.assertEqual((status, out), (2, ""))
        self.assertEqual(
            err, "error: new schema: cannot read file (FileNotFoundError)\n"
        )

    def test_json_output_is_stable_and_omits_enum_values(self):
        names = ("order_v1.json", "order_v2_breaking.json")
        first = run("diff", *names, options=("--format", "json"))
        self.assertEqual(first, run("diff", *names, options=("--format", "json")))
        document = json.loads(first[1])
        self.assertEqual(document["result"], "breaking")
        self.assertEqual(len(document["findings"]), 5)
        self.assertEqual(
            set(document["findings"][0]), {"code", "path", "reason", "status"}
        )
        self.assertNotIn("shipped", first[1])


class ValidateCommandTests(unittest.TestCase):
    def test_reports_locations_without_record_content(self):
        status, out, err = run("validate", "order_v1.json", "orders.jsonl")
        self.assertEqual((status, out, err), (1, VALIDATE_OUTPUT, ""))
        self.assertNotIn("SECRET", out)

    def test_unsupported_schema_checks_nothing(self):
        status, out, _ = run("validate", "order_v2_unknown.json", "orders.jsonl")
        self.assertEqual(status, 3)
        self.assertIn("no records were checked", out)


class OfflineTests(unittest.TestCase):
    def test_package_imports_only_allowed_standard_modules(self):
        allowed = {"argparse", "dataclasses", "decimal", "json", "re", "sys"}
        imported = set()
        for source in sorted((ROOT / "data_contract_diff").glob("*.py")):
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    imported.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    imported.add(node.module)
        self.assertEqual(imported - allowed, set())


if __name__ == "__main__":
    unittest.main()
