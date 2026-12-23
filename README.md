# Data Contract Diff

A small local command-line tool that compares two JSON Schema files and answers
one question:

> Is every value accepted by the **old** (producer) schema also accepted by the
> **new** (consumer) schema?

It supports a small subset of JSON Schema and reports anything outside it as
`unknown`. **It is not a JSON Schema validator and does not claim compliance
with any JSON Schema draft.**

It uses only the Python standard library (3.10 or later) and makes no network
requests, collects no telemetry, never follows references, and never modifies
its input.

## Usage

Run from the repository root; there is nothing to install.

```
python -m data_contract_diff diff OLD.json NEW.json [--policy backward|strict] [--summary] [--guidance] [--format text|json]
python -m data_contract_diff validate SCHEMA.json DATA.jsonl [--format text|json]
```

| Exit status | `diff` | `validate` |
| --- | --- | --- |
| 0 | compatible | every record is valid |
| 1 | breaking | at least one record is invalid |
| 2 | usage error, unreadable file, or malformed schema | same |
| 3 | unknown: an unsupported construct was found | same; no records are checked |

If a comparison has both breaking and unknown findings, the result is breaking.
The `diff` column describes the default policy, `backward`; see
[Policies](#policies) for `strict`.

`validate` is a convenience for checking synthetic JSON Lines samples. Blank
lines are skipped. Do not commit real customer data as samples.

### Policies

A policy decides the verdict and exit status of `diff`. It never changes the
findings or `result`.

| Findings | `backward` (default) | `strict` |
| --- | --- | --- |
| none | pass, 0 | pass, 0 |
| compatible only | pass, 0 | **fail, 1** |
| unknown, none breaking | inconclusive, 3 | **fail, 1** |
| any breaking | fail, 1 | fail, 1 |

- `backward` asks whether the new schema accepts all old data.
- `strict` passes only if the comparison has no findings, for example to guard a
  frozen contract. Reordered keys and changes to ignored keywords such as
  `description` still pass, as do equivalent spellings of a finite type:
  `{"type": "boolean"}` and `{"enum": [true, false]}`, or `{"type": "null"}` and
  `{"enum": [null]}`, in either direction. An unsupported construct always fails,
  even if it is identical in both files, because equivalence cannot be shown.

`strict` is conservative: a failure does not prove that the schemas accept
different values. If additional properties are allowed, declaring an optional
unrestricted property (`"properties": {"a": {}}`) accepts the same data as leaving
it undeclared. The tool still reports `PROPERTY_ADDED` or `PROPERTY_UNDECLARED`,
because the declared contract changed, so `strict` fails in both directions.

Malformed input exits with 2 under both policies. The `policy` and `verdict`
lines (or JSON keys) appear only if `--policy` is given:

```
result: compatible
direction: old producer data -> new consumer schema
policy: strict
verdict: fail
findings: 3 (breaking: 0, unknown: 0, compatible: 3)
```

### Summary

`diff --summary` replaces the list of findings with counts per severity, so the
output has a fixed number of lines however large the schemas are. It contains no
paths or property names. It does not affect the exit status.

```
result: breaking
direction: old producer data -> new consumer schema
findings: 5 (breaking: 4, unknown: 0, compatible: 1)
```

### Migration guidance

`diff --guidance` adds one entry for each kind of change found: its rule code,
how often it occurs, an action, and general advice. The rest of the output and
the exit status stay the same.

| Findings | Action | Meaning |
| --- | --- | --- |
| breaking | `migrate` | old data, producers, or the new schema must change first |
| unknown | `manual` | the construct is unsupported; a person must review it |
| compatible | `none` | old data needs no change; the advice covers rollout order |

```
GUIDANCE REQUIRED_ADDED (count: 1, action: migrate) Keep the property optional until every producer sends it and old data has been backfilled, then require it.
```

The advice is fixed text chosen by rule code, listed in
`data_contract_diff/guidance.py`. It contains nothing from your schemas and
cannot account for how your systems are deployed. The tool never edits schemas,
migrates data, or generates migration scripts. If there are no findings, no
guidance lines are printed. With `--summary`, output stays bounded by the number
of rule codes.

### JSON output

Keys are sorted, output is ASCII, and lists have a deterministic order. Errors go
to standard error as text, with nothing on standard output.

| Command | Top-level keys |
| --- | --- |
| `diff` | `direction`, `result`, `findings` (each: `code`, `path`, `reason`, `status`) |
| `diff --summary` | `direction`, `result`, `summary` (`breaking`, `unknown`, `compatible`, `total`; zeros included) |
| `diff --policy ...` | also `policy` and `verdict` (`pass`, `fail`, or `inconclusive`) |
| `diff --guidance` | also `guidance` (each: `action`, `advice`, `code`, `count`, `status`) |
| `validate` | `result`, `records`, `invalid`, `problems` (each: `code`, `line`, `path`, `reason`) |
| `validate`, unsupported schema | `result`, `unsupported` (each: `path`, `reason`) |

Programs should rely on `result`, `verdict`, `status`, `code`, and `action`, not
on the wording of `reason` or `advice`. Exact output is checked in
`tests/test_output_contract.py`, `tests/test_policy.py`, and
`tests/test_guidance.py`.

### What the output reveals

Reports contain JSON paths, rule codes, type names, counts, and reasons. Paths
include property names **from the schemas**, and names of unsupported keywords are
shown. Enum values, record values, and property names found only in the data are
never printed.

## Supported subset

| Construct | Support |
| --- | --- |
| `type` | `string`, `number`, `integer`, `boolean`, `null`, `object`, or a list of these |
| `enum` | strings, numbers, booleans, and `null` |
| `properties` | nested schemas, up to 100 levels |
| `required` | array of property names |
| `additionalProperties` | `true` or `false`; omitted means `true` |
| Nullability | `null` in `type`; if there is an `enum`, it must also list `null` |

These keywords are ignored because they do not affect which values are accepted:
`$schema`, `$id`, `$comment`, `$defs`, `definitions`, `title`, `description`,
`default`, `examples`, `deprecated`, `readOnly`, `writeOnly`.

Everything else is `unknown`, including `$ref` (local or remote), arrays,
`const`, `pattern`, `format`, numeric and length limits, `allOf`/`anyOf`/`oneOf`,
boolean schemas, schema-valued `additionalProperties`, OpenAPI `nullable`, and
custom keywords. An unsupported construct is reported even if it is identical in
both files, and the schema node that contains it is not compared.

Malformed schemas, such as an unknown type name, a non-array `required`, or
duplicate JSON keys, are errors. The contents of unsupported keywords are not
checked.

## Compatibility rules

| Change | Classification |
| --- | --- |
| New required key, or an optional key made required | breaking |
| Required key made optional | compatible |
| Optional key added; old has `additionalProperties: false` | compatible |
| Optional restricted key added; old allows additional properties | **breaking** |
| Key removed; new has `additionalProperties: false` | breaking |
| Key removed; new allows additional properties | compatible |
| `additionalProperties` changed from `true` to `false` | breaking |
| Type removed, `null` removed, or `number` changed to `integer` | breaking |
| Type added, `null` added, or `integer` changed to `number` | compatible |
| Enum value removed, or enum added to unrestricted values | breaking |
| Enum value added, or enum removed | compatible |
| Enum listing every value of `boolean` and/or `null` swapped with the equivalent `type` | no finding |

The fourth row is often a surprise. If the old schema is open, old data may
already contain the new key with any value, and the new schema could reject it.
Set `additionalProperties: false` in the old schema if producers never send
undeclared keys.

Only this direction is checked. To ask whether new data suits an old consumer,
swap the two arguments; the output labels then refer to the argument positions.

## Limitations

- Schemas that no value can satisfy are not detected, so a change may be reported
  as breaking even though no old value could exist.
- Compatibility means structural acceptance only, not unchanged meaning.

## Architecture

```
cli.py ──> schema.py     strict JSON loading; parse into Schema; collect unsupported constructs
       ├─> compare.py    compare two Schemas; return sorted Findings
       ├─> policy.py     turn Findings into a verdict under a named policy
       ├─> guidance.py   look up fixed migration advice by rule code
       └─> validate.py   check JSON Lines records against one Schema
```

- `Schema` represents only what the tool fully understands. Other constructs are
  recorded separately, so they cannot silently count as compatible.
- `number` is modelled as "integer" plus "non-integer number", which reduces type
  comparison to set operations. Integral values such as `1.0` are integers.
- Findings are sorted by path, severity, code, and reason. Output does not depend
  on key order, time, locale, or file paths.
- `cli.py` handles files, output, and exit statuses; the other modules do no I/O
  of their own.

## Verification

From the repository root (use `python3` where `python` is not available):

```
python -m unittest discover -s tests -t . -v
```

The suite has 77 tests, so a passing run ends with this (the time varies):

```
Ran 77 tests in <time>s

OK
```

### Recorded runs

Reported by the project coordinator (Python version not recorded):

| Code version | Check | Reported result |
| --- | --- | --- |
| Initial v0.1 | Unit tests, Windows, 2026-12-23 | `Ran 45 tests in 0.014s`, `OK`, exit 0 |
| Initial v0.1 | The five commands in the next section | exit 0, 1, 3, 2, 1; findings as shown there |
| With `--summary` | Unit tests | 52 tests in 0.019 s, `OK`, exit 0 |
| With `--summary` | `diff --summary` on the breaking fixture | output as shown under [Summary](#summary), exit 1 |
| With `--policy` | Unit tests | 60 tests in 0.037 s, `OK`, exit 0 |
| With `--policy` | `diff --policy strict --summary` on the compatible fixture | output as shown under [Policies](#policies), exit 1 |

The later run of the version with `--guidance` is described under
[Local verification](#local-verification), together with the verified 77-test run
for the symmetric finite enum/type comparison. The hosted CI workflow has not
yet been run.

### Expected command output

`tests/test_cli.py` asserts the text and exit statuses below. The coordinator
reported results rather than a verbatim transcript, so these blocks are the
expected text, not a capture. After each command, check the exit status with
`echo $?` (POSIX shells) or `$LASTEXITCODE` (PowerShell).

**Compatible: exit status 0**

```
python -m data_contract_diff diff fixtures/order_v1.json fixtures/order_v2_compatible.json
```

```
result: compatible
direction: old producer data -> new consumer schema
COMPATIBLE $.coupon [PROPERTY_ADDED] optional property added; the old schema forbids it, so old data cannot contain it
COMPATIBLE $.quantity [TYPE_WIDENED] newly accepted type(s): non-integer number
COMPATIBLE $.status [ENUM_WIDENED] 1 enum value(s) added
```

**Breaking: exit status 1**

```
python -m data_contract_diff diff fixtures/order_v1.json fixtures/order_v2_breaking.json
```

```
result: breaking
direction: old producer data -> new consumer schema
BREAKING $.currency [REQUIRED_ADDED] property is now required; old data may omit it
BREAKING $.note [NULL_DISALLOWED] null was accepted and is now rejected
BREAKING $.quantity [TYPE_NARROWED] no longer accepted type(s): integer
COMPATIBLE $.quantity [TYPE_WIDENED] newly accepted type(s): string
BREAKING $.status [ENUM_NARROWED] 1 previously accepted enum value(s) now rejected
```

**Unknown: exit status 3**

```
python -m data_contract_diff diff fixtures/order_v1.json fixtures/order_v2_unknown.json
```

```
result: unknown
direction: old producer data -> new consumer schema
UNKNOWN $.note [UNSUPPORTED] new schema: unsupported keyword "$ref"
```

**Malformed: exit status 2, message on standard error**

```
python -m data_contract_diff diff fixtures/order_v1.json fixtures/malformed.json
```

```
error: new schema: $: 'required' must be an array of strings
```

**Record validation: exit status 1**

```
python -m data_contract_diff validate fixtures/order_v1.json fixtures/orders.jsonl
```

```
result: invalid
records: 3, invalid: 2
line 2 $.quantity [TYPE_MISMATCH] expected integer; found non-integer number
line 2 $.status [ENUM_MISMATCH] value is not in the enum
line 3 $.id [REQUIRED_MISSING] required property is missing
line 3 $ [ADDITIONAL_FORBIDDEN] 1 undeclared property(ies) not allowed
```

All fixtures are synthetic.

## Local verification

These results are for the version with `--guidance`, before the finite enum/type
comparison became symmetric; they do not cover the 7 tests added with that change.

On Windows with Python 3.13.7 (2026-12-23), the same test discovery as CI,
`python -B -m unittest discover -s tests -t . -q`, passed 70 tests.
Standalone synthetic CLI checks with `--summary --guidance --format json`
returned compatible (0), breaking (1), and unknown (3), with parseable JSON.
Record validation returned 1 for three records, two invalid as expected.
After the symmetric finite enum/type comparison change, the coordinator ran
`python -B -m unittest discover -s tests -t . -q` on Windows with Python
3.13.7 on 2026-12-23: 77 tests passed in 0.051 s (exit 0). An independent
source-and-test review reported no remaining product blockers. Hosted CI remains
pending.

## Development

**Code style**

- Follow PEP 8 with 4-space indentation. Use the standard library only.
- Prefer small pure functions and immutable data; keep file access in `cli.py`.
- Comment on why, not what. Never put input values in messages.
- Keep output deterministic: sort anything that comes from a set or mapping.

**Lifecycle**

- Status: v0.1, early development. Rule codes, JSON output, and exit statuses may
  change between 0.x versions.
- A new schema construct needs parsing, comparison, validation, tests, and an
  update to the tables above. Until then it stays `unknown`.
- A new rule code needs an entry in `guidance.py`; a test enforces this.
- When a change affects output, update the exact-output tests and this README
  together. Prefer opt-in flags over changes to existing output.
- CI runs the unit tests on pushes to `main` and on pull requests. Releases are
  manual and made only by the owner; there is no release automation.

## License

MIT. See [LICENSE](LICENSE).
