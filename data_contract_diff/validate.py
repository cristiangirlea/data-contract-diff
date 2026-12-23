"""Validate JSON Lines records against a fully supported schema.

Problems never include record values or property names that appear only in the
data; undeclared properties are reported as a count.
"""

from dataclasses import dataclass

from .schema import InputError, atom_of, child_path, describe_atoms, load_json


@dataclass(frozen=True)
class Problem:
    line: int
    path: str
    code: str
    reason: str


def validate_lines(schema, lines):
    """Validate an iterable of byte lines; return (record count, problems).

    The caller must first check that the schema has no unsupported constructs.
    """
    records = 0
    problems = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        records += 1
        try:
            value = load_json(line)
        except InputError:
            problems.append(
                Problem(number, "$", "INVALID_JSON", "record is not strict JSON")
            )
            continue
        problems.extend(
            Problem(number, *details) for details in _check(schema, value, "$")
        )
    return records, problems


def _check(schema, value, path):
    atom = atom_of(value)
    if atom not in schema.types:
        yield (path, "TYPE_MISMATCH",
               f"expected {describe_atoms(schema.types)}; found {describe_atoms({atom})}")
        return
    if schema.enum is not None:
        # Containers are never in a supported enum and are not hashable.
        if atom in ("object", "array") or (atom, value) not in schema.enum:
            yield path, "ENUM_MISMATCH", "value is not in the enum"
        return
    if atom != "object":
        return
    for name in sorted(schema.required - value.keys()):
        yield (child_path(path, name), "REQUIRED_MISSING",
               "required property is missing")
    if not schema.additional:
        extra = len(value.keys() - schema.properties.keys())
        if extra:
            yield (path, "ADDITIONAL_FORBIDDEN",
                   f"{extra} undeclared property(ies) not allowed")
    for name, child in schema.properties.items():
        if name in value:
            yield from _check(child, value[name], child_path(path, name))
