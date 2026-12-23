"""Command-line interface: argument handling, output, and exit statuses."""

import argparse
import json
import sys
from dataclasses import asdict

from . import __version__
from .compare import BREAKING, COMPATIBLE, UNKNOWN, compare, overall, summarize
from .guidance import guide
from .policy import DEFAULT_POLICY, FAIL, INCONCLUSIVE, PASS, POLICIES, evaluate
from .schema import InputError, iter_unsupported, load_json, parse_schema
from .validate import validate_lines

EXIT_OK = 0
EXIT_FAILED = 1  # the policy failed, or records are invalid
EXIT_ERROR = 2  # usage error, unreadable input, or malformed schema
EXIT_UNKNOWN = 3

DIRECTION = "old producer data -> new consumer schema"
_VERDICT_EXIT = {PASS: EXIT_OK, FAIL: EXIT_FAILED, INCONCLUSIVE: EXIT_UNKNOWN}


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="data_contract_diff",
        description="Compare two local JSON Schema files under a small, "
        "documented subset.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    diff = commands.add_parser(
        "diff", help="check that old producer data is accepted by the new schema"
    )
    diff.add_argument("old", help="path to the old (producer) schema")
    diff.add_argument("new", help="path to the new (consumer) schema")
    diff.add_argument(
        "--summary",
        action="store_true",
        help="print counts per severity instead of individual findings",
    )
    diff.add_argument(
        "--guidance",
        action="store_true",
        help="also print migration advice for each kind of change found",
    )
    # No argparse default: the policy is printed only when explicitly requested,
    # which keeps the default output unchanged.
    diff.add_argument(
        "--policy",
        choices=tuple(POLICIES),
        help="set the exit status by this policy and print its verdict "
        f"(without this option, {DEFAULT_POLICY} sets the exit status)",
    )

    validate = commands.add_parser(
        "validate", help="validate synthetic JSON Lines records against a schema"
    )
    validate.add_argument("schema", help="path to the schema")
    validate.add_argument("data", help="path to the JSON Lines file")

    for command in (diff, validate):
        command.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def _load_schema(path, label):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except (OSError, ValueError) as exc:
        raise InputError(f"{label}: cannot read file ({type(exc).__name__})") from None
    try:
        return parse_schema(load_json(data))
    except InputError as exc:
        raise InputError(f"{label}: {exc}") from None


def _emit(output_format, document, lines):
    if output_format == "json":
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        print("\n".join(lines))


def _run_diff(args):
    old = _load_schema(args.old, "old schema")
    new = _load_schema(args.new, "new schema")
    findings = compare(old, new)
    result = overall(findings)
    verdict = evaluate(args.policy or DEFAULT_POLICY, findings)
    lines = [f"result: {result}", f"direction: {DIRECTION}"]
    document = {"direction": DIRECTION, "result": result}
    if args.policy:
        lines.extend([f"policy: {args.policy}", f"verdict: {verdict}"])
        document.update(policy=args.policy, verdict=verdict)
    if args.summary:
        counts = summarize(findings)
        lines.append(
            f"findings: {counts['total']} (breaking: {counts[BREAKING]}, "
            f"unknown: {counts[UNKNOWN]}, compatible: {counts[COMPATIBLE]})"
        )
        document["summary"] = counts
    else:
        lines.extend(
            f"{f.status.upper()} {f.path} [{f.code}] {f.reason}" for f in findings
        )
        if not findings:
            lines.append("no differences found within the supported subset")
        document["findings"] = [asdict(f) for f in findings]
    if args.guidance:
        guidance = guide(findings)
        lines.extend(
            f"GUIDANCE {g.code} (count: {g.count}, action: {g.action}) {g.advice}"
            for g in guidance
        )
        document["guidance"] = [asdict(g) for g in guidance]
    _emit(args.format, document, lines)
    return _VERDICT_EXIT[verdict]


def _run_validate(args):
    schema = _load_schema(args.schema, "schema")
    unsupported = sorted(iter_unsupported(schema))
    if unsupported:
        document = {
            "result": UNKNOWN,
            "unsupported": [
                {"path": path, "reason": f"unsupported {what}"}
                for path, what in unsupported
            ],
        }
        lines = [f"result: {UNKNOWN}", "no records were checked"]
        lines.extend(
            f"UNKNOWN {path} [UNSUPPORTED] unsupported {what}"
            for path, what in unsupported
        )
        _emit(args.format, document, lines)
        return EXIT_UNKNOWN

    try:
        with open(args.data, "rb") as handle:
            records, problems = validate_lines(schema, handle)
    except (OSError, ValueError) as exc:
        raise InputError(f"data: cannot read file ({type(exc).__name__})") from None
    invalid = len({problem.line for problem in problems})
    result = "invalid" if invalid else "valid"
    lines = [f"result: {result}", f"records: {records}, invalid: {invalid}"]
    lines.extend(f"line {p.line} {p.path} [{p.code}] {p.reason}" for p in problems)
    document = {
        "invalid": invalid,
        "problems": [asdict(p) for p in problems],
        "records": records,
        "result": result,
    }
    _emit(args.format, document, lines)
    return EXIT_FAILED if invalid else EXIT_OK


def main(argv=None):
    args = _build_parser().parse_args(argv)
    run = _run_diff if args.command == "diff" else _run_validate
    try:
        return run(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
    except Exception as exc:
        # An uncaught exception would exit with 1, which means "breaking".
        print(f"error: internal failure ({type(exc).__name__})", file=sys.stderr)
    return EXIT_ERROR
