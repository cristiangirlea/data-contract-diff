import ast
import json
import unittest

from data_contract_diff.compare import BREAKING, COMPATIBLE, UNKNOWN, Finding
from data_contract_diff.guidance import ACTIONS, ADVICE, guide

from .test_cli import FIXTURES, MALFORMED_OUTPUT, ROOT, run

BREAKING_SUMMARY_TEXT = """\
result: breaking
direction: old producer data -> new consumer schema
findings: 5 (breaking: 4, unknown: 0, compatible: 1)
GUIDANCE ENUM_NARROWED (count: 1, action: migrate) Keep accepting the removed values until producers stop sending them and old data has been remapped.
GUIDANCE NULL_DISALLOWED (count: 1, action: migrate) Keep accepting null until producers stop sending it and nulls in old data have been replaced.
GUIDANCE REQUIRED_ADDED (count: 1, action: migrate) Keep the property optional until every producer sends it and old data has been backfilled, then require it.
GUIDANCE TYPE_NARROWED (count: 1, action: migrate) Accept both the old and new types during a transition, and convert old data before removing the old type.
GUIDANCE TYPE_WIDENED (count: 1, action: none) Old data needs no change. Update consumers before producers send the added types.
"""
UNKNOWN_JSON = r"""{
  "direction": "old producer data -> new consumer schema",
  "findings": [
    {
      "code": "UNSUPPORTED",
      "path": "$.note",
      "reason": "new schema: unsupported keyword \"$ref\"",
      "status": "unknown"
    }
  ],
  "guidance": [
    {
      "action": "manual",
      "advice": "Compatibility is unknown. Review this construct manually in both schemas; no migration advice is available.",
      "code": "UNSUPPORTED",
      "count": 1,
      "status": "unknown"
    }
  ],
  "result": "unknown"
}
"""
NEW_SCHEMAS = (
    "order_v1.json",
    "order_v2_compatible.json",
    "order_v2_breaking.json",
    "order_v2_unknown.json",
)


def codes_in_compare():
    """Return every rule code passed to Finding(...) in compare.py."""
    path = ROOT / "data_contract_diff" / "compare.py"
    return {
        node.args[2].value
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "Finding"
    }


class GuideTests(unittest.TestCase):
    def test_every_code_has_advice_and_no_advice_is_unused(self):
        self.assertEqual(set(ADVICE), codes_in_compare())

    def test_every_status_has_an_action(self):
        self.assertEqual(
            ACTIONS,
            {BREAKING: "migrate", UNKNOWN: "manual", COMPATIBLE: "none"},
        )

    def test_entries_are_grouped_and_ordered(self):
        findings = [
            Finding("$.a", COMPATIBLE, "ENUM_WIDENED", "reason"),
            Finding("$.b", UNKNOWN, "UNSUPPORTED", "reason"),
            Finding("$.c", BREAKING, "TYPE_NARROWED", "reason"),
            Finding("$.d", BREAKING, "ENUM_NARROWED", "reason"),
            Finding("$.e", BREAKING, "TYPE_NARROWED", "reason"),
        ]
        entries = guide(findings)
        self.assertEqual(
            [(g.code, g.count, g.action) for g in entries],
            [
                ("ENUM_NARROWED", 1, "migrate"),
                ("TYPE_NARROWED", 2, "migrate"),
                ("UNSUPPORTED", 1, "manual"),
                ("ENUM_WIDENED", 1, "none"),
            ],
        )
        self.assertEqual(entries, guide(list(reversed(findings))))


class GuidanceCommandTests(unittest.TestCase):
    def test_text_with_summary(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_breaking.json",
                options=("--summary", "--guidance")),
            (1, BREAKING_SUMMARY_TEXT, ""),
        )

    def test_unsupported_json_is_manual(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_unknown.json",
                options=("--guidance", "--format", "json")),
            (3, UNKNOWN_JSON, ""),
        )

    def test_no_findings_gives_an_empty_list(self):
        status, out, _ = run("diff", "order_v1.json", "order_v1.json",
                             options=("--guidance", "--format", "json"))
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(out)["guidance"], [])

    def test_guidance_only_adds_to_existing_output(self):
        for new in NEW_SCHEMAS:
            for extra in ((), ("--policy", "strict")):
                with self.subTest(new=new, extra=extra):
                    status, out, _ = run("diff", "order_v1.json", new, options=extra)
                    guided_status, guided_out, _ = run(
                        "diff", "order_v1.json", new, options=(*extra, "--guidance")
                    )
                    self.assertEqual(guided_status, status)
                    self.assertTrue(guided_out.startswith(out))
                    added = guided_out[len(out):].splitlines()
                    self.assertTrue(
                        all(line.startswith("GUIDANCE ") for line in added)
                    )

    def test_guidance_contains_no_schema_content(self):
        _, out, _ = run("diff", "order_v1.json", "order_v2_breaking.json",
                        options=("--summary", "--guidance", "--format", "json"))
        for content in ("$", "currency", "quantity", "shipped"):
            with self.subTest(content):
                self.assertNotIn(content, out)

    def test_input_files_are_not_modified(self):
        names = ("order_v1.json", "order_v2_breaking.json")
        before = [(FIXTURES / name).read_bytes() for name in names]
        run("diff", *names, options=("--guidance",))
        self.assertEqual(before, [(FIXTURES / name).read_bytes() for name in names])

    def test_malformed_schema_gives_no_guidance(self):
        self.assertEqual(
            run("diff", "order_v1.json", "malformed.json", options=("--guidance",)),
            (2, "", MALFORMED_OUTPUT),
        )


if __name__ == "__main__":
    unittest.main()
