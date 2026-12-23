import contextlib
import io
import json
import unittest

from data_contract_diff.compare import (
    BREAKING,
    COMPATIBLE,
    UNKNOWN,
    Finding,
    compare,
)
from data_contract_diff.policy import POLICIES, evaluate
from data_contract_diff.schema import parse_schema

from .test_cli import MALFORMED_OUTPUT, run

STRICT_TEXT = """\
result: compatible
direction: old producer data -> new consumer schema
policy: strict
verdict: fail
COMPATIBLE $.coupon [PROPERTY_ADDED] optional property added; the old schema forbids it, so old data cannot contain it
COMPATIBLE $.quantity [TYPE_WIDENED] newly accepted type(s): non-integer number
COMPATIBLE $.status [ENUM_WIDENED] 1 enum value(s) added
"""
STRICT_SUMMARY_JSON = """\
{
  "direction": "old producer data -> new consumer schema",
  "policy": "strict",
  "result": "unknown",
  "summary": {
    "breaking": 0,
    "compatible": 0,
    "total": 1,
    "unknown": 1
  },
  "verdict": "fail"
}
"""
NEW_SCHEMAS = (
    "order_v1.json",
    "order_v1_equivalent.json",
    "order_v2_compatible.json",
    "order_v2_breaking.json",
    "order_v2_unknown.json",
)


class EvaluateTests(unittest.TestCase):
    def test_every_policy_handles_every_severity(self):
        for name, rules in POLICIES.items():
            with self.subTest(name):
                self.assertEqual(set(rules), {BREAKING, UNKNOWN, COMPATIBLE})

    def test_verdicts(self):
        cases = [
            # severities present, backward, strict
            ((), "pass", "pass"),
            ((COMPATIBLE,), "pass", "fail"),
            ((UNKNOWN,), "inconclusive", "fail"),
            ((BREAKING,), "fail", "fail"),
            ((COMPATIBLE, UNKNOWN), "inconclusive", "fail"),
            ((COMPATIBLE, UNKNOWN, BREAKING), "fail", "fail"),
        ]
        for statuses, backward, strict in cases:
            findings = [Finding("$", status, "CODE", "reason") for status in statuses]
            with self.subTest(statuses):
                self.assertEqual(evaluate("backward", findings), backward)
                self.assertEqual(evaluate("strict", findings), strict)


class SchemaVerdictTests(unittest.TestCase):
    def assert_verdicts(self, old, new, backward, strict):
        findings = compare(parse_schema(old), parse_schema(new))
        self.assertEqual(evaluate("backward", findings), backward)
        self.assertEqual(evaluate("strict", findings), strict)

    def test_strict_accepts_finite_enum_and_type_spellings_both_ways(self):
        typed = {"type": ["boolean", "null"]}
        listed = {"enum": [True, False, None]}
        self.assert_verdicts(typed, listed, "pass", "pass")
        self.assert_verdicts(listed, typed, "pass", "pass")

    def test_strict_still_rejects_a_widening_enum_removal(self):
        self.assert_verdicts({"enum": [True]}, {"type": "boolean"}, "pass", "fail")

    def test_strict_rejects_declaring_an_unrestricted_property(self):
        # Deliberately conservative: both schemas accept the same values.
        undeclared = {"type": "object"}
        declared = {"type": "object", "properties": {"a": {}}}
        self.assert_verdicts(undeclared, declared, "pass", "fail")
        self.assert_verdicts(declared, undeclared, "pass", "fail")


class PolicyCommandTests(unittest.TestCase):
    def test_exit_statuses_and_verdicts(self):
        expected = {
            "backward": [(0, "pass"), (0, "pass"), (0, "pass"),
                         (1, "fail"), (3, "inconclusive")],
            "strict": [(0, "pass"), (0, "pass"), (1, "fail"),
                       (1, "fail"), (1, "fail")],
        }
        for policy, outcomes in expected.items():
            for new, (status, verdict) in zip(NEW_SCHEMAS, outcomes):
                with self.subTest(policy=policy, new=new):
                    actual, out, err = run(
                        "diff", "order_v1.json", new,
                        options=("--policy", policy, "--format", "json"),
                    )
                    document = json.loads(out)
                    self.assertEqual((actual, err), (status, ""))
                    self.assertEqual(document["policy"], policy)
                    self.assertEqual(document["verdict"], verdict)

    def test_explicit_backward_only_adds_policy_lines_to_the_default(self):
        for new in NEW_SCHEMAS:
            for extra in ((), ("--summary",)):
                with self.subTest(new=new, extra=extra):
                    status, out, _ = run("diff", "order_v1.json", new, options=extra)
                    explicit_status, explicit_out, _ = run(
                        "diff", "order_v1.json", new,
                        options=("--policy", "backward", *extra),
                    )
                    self.assertEqual(explicit_status, status)
                    lines = explicit_out.splitlines()
                    self.assertEqual(lines[2], "policy: backward")
                    self.assertTrue(lines[3].startswith("verdict: "))
                    self.assertEqual(lines[:2] + lines[4:], out.splitlines())

    def test_strict_text_output(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_compatible.json",
                options=("--policy", "strict")),
            (1, STRICT_TEXT, ""),
        )

    def test_strict_summary_json_keeps_the_unknown_result(self):
        self.assertEqual(
            run("diff", "order_v1.json", "order_v2_unknown.json",
                options=("--policy", "strict", "--summary", "--format", "json")),
            (1, STRICT_SUMMARY_JSON, ""),
        )

    def test_malformed_schema_is_an_error_under_strict(self):
        self.assertEqual(
            run("diff", "order_v1.json", "malformed.json",
                options=("--policy", "strict")),
            (2, "", MALFORMED_OUTPUT),
        )

    def test_unrecognized_policy_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                run("diff", "order_v1.json", "order_v1.json",
                    options=("--policy", "other"))
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
