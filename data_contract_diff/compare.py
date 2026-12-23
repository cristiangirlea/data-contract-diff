"""Decide whether every value the old schema accepts is accepted by the new one."""

from dataclasses import dataclass

from .schema import (
    ALL_ATOMS,
    atom_of,
    child_path,
    describe_atoms,
    iter_unsupported,
)

BREAKING = "breaking"
UNKNOWN = "unknown"
COMPATIBLE = "compatible"
SEVERITY = (BREAKING, UNKNOWN, COMPATIBLE)


@dataclass(frozen=True)
class Finding:
    path: str
    status: str
    code: str
    reason: str


def compare(old, new):
    """Return all findings in a deterministic order."""
    findings = [
        Finding(path, UNKNOWN, "UNSUPPORTED", f"{side} schema: unsupported {what}")
        for side, schema in (("old", old), ("new", new))
        for path, what in iter_unsupported(schema)
    ]
    findings.extend(_compare_node(old, new, "$"))
    return sorted(
        findings,
        key=lambda f: (f.path, SEVERITY.index(f.status), f.code, f.reason),
    )


def overall(findings):
    """Return the most severe status; no findings means compatible."""
    statuses = {finding.status for finding in findings}
    return next((s for s in SEVERITY if s in statuses), COMPATIBLE)


def summarize(findings):
    """Count findings per status; every key is present even when zero."""
    counts = dict.fromkeys(SEVERITY, 0)
    for finding in findings:
        counts[finding.status] += 1
    return {**counts, "total": len(findings)}


def _compare_node(old, new, path):
    if old.unsupported or new.unsupported:
        return  # Already reported as unknown; nothing below can be trusted.
    yield from _compare_types(old, new, path)
    yield from _compare_enums(old, new, path)
    # Supported enums hold only scalars, so an enum rules out objects.
    if "object" in _accepted_atoms(old) & _accepted_atoms(new):
        yield from _compare_objects(old, new, path)


def _accepted_atoms(schema):
    if schema.enum is None:
        return schema.types
    return frozenset(atom for atom, _ in schema.enum)


def _compare_types(old, new, path):
    before = _accepted_atoms(old)
    # Declared types only: values lost to an enum are reported as enum changes.
    removed = before - new.types
    added = _accepted_atoms(new) - before
    if "null" in removed:
        yield Finding(path, BREAKING, "NULL_DISALLOWED",
                      "null was accepted and is now rejected")
    if removed - {"null"}:
        yield Finding(path, BREAKING, "TYPE_NARROWED",
                      f"no longer accepted type(s): {describe_atoms(removed - {'null'})}")
    if "null" in added:
        yield Finding(path, COMPATIBLE, "NULL_ALLOWED", "null is now accepted")
    if added - {"null"}:
        yield Finding(path, COMPATIBLE, "TYPE_WIDENED",
                      f"newly accepted type(s): {describe_atoms(added - {'null'})}")


def _compare_enums(old, new, path):
    if old.enum is None and new.enum is None:
        return
    if new.enum is None:
        # All new types, not just shared ones: a widened type also lifts the enum.
        if not all(_enum_covers(old.enum, atom) for atom in new.types):
            yield Finding(path, COMPATIBLE, "ENUM_REMOVED",
                          "enum restriction removed")
        return
    if old.enum is None:
        shared = old.types & new.types
        if not all(_enum_covers(new.enum, atom) for atom in shared):
            yield Finding(path, BREAKING, "ENUM_ADDED",
                          "enum now restricts previously unrestricted values")
        return
    rejected = {
        pair for pair in old.enum if pair[0] in new.types and pair not in new.enum
    }
    added = new.enum - old.enum
    if rejected:
        yield Finding(path, BREAKING, "ENUM_NARROWED",
                      f"{len(rejected)} previously accepted enum value(s) now rejected")
    if added:
        yield Finding(path, COMPATIBLE, "ENUM_WIDENED",
                      f"{len(added)} enum value(s) added")


def _enum_covers(enum, atom):
    """True if the enum lists every value of a type (only finite types can)."""
    finite = {"null": (None,), "boolean": (False, True)}
    values = finite.get(atom)
    return values is not None and all((atom_of(v), v) in enum for v in values)


def _accepts_anything(schema):
    return (
        schema.types == ALL_ATOMS
        and schema.enum is None
        and not schema.required
        and schema.additional
        and all(_accepts_anything(child) for child in schema.properties.values())
    )


def _compare_objects(old, new, path):
    if old.additional and not new.additional:
        yield Finding(path, BREAKING, "ADDITIONAL_FORBIDDEN",
                      "additional properties were accepted and are now rejected")
    if new.additional and not old.additional:
        yield Finding(path, COMPATIBLE, "ADDITIONAL_ALLOWED",
                      "additional properties are now accepted")

    names = set(old.properties) | set(new.properties) | old.required | new.required
    for name in sorted(names):
        yield from _compare_property(old, new, name, child_path(path, name))


def _compare_property(old, new, name, path):
    newly_required = name in new.required and name not in old.required
    if newly_required:
        yield Finding(path, BREAKING, "REQUIRED_ADDED",
                      "property is now required; old data may omit it")
    if name in old.required and name not in new.required:
        yield Finding(path, COMPATIBLE, "REQUIRED_REMOVED",
                      "property is no longer required")

    before = old.properties.get(name)
    after = new.properties.get(name)

    if before is None and not old.additional:
        # Old data can never contain this property, so its schema is irrelevant.
        if after is not None and not newly_required:
            yield Finding(path, COMPATIBLE, "PROPERTY_ADDED",
                          "optional property added; the old schema forbids it, "
                          "so old data cannot contain it")
        return
    if after is None:
        if before is None:
            return  # Undeclared on both sides; covered by the parent findings.
        if new.additional:
            yield Finding(path, COMPATIBLE, "PROPERTY_UNDECLARED",
                          "property is no longer declared but is still accepted")
        else:
            yield Finding(path, BREAKING, "PROPERTY_FORBIDDEN",
                          "property was accepted and is now rejected")
        return
    if before is not None:
        yield from _compare_node(before, after, path)
        return
    # Old data may already hold any value here as an additional property.
    if after.unsupported:
        return
    if not _accepts_anything(after):
        yield Finding(path, BREAKING, "OPEN_PROPERTY_CONSTRAINED",
                      "the old schema accepts any value here as an additional "
                      "property; the new schema restricts it")
    elif not newly_required:
        yield Finding(path, COMPATIBLE, "PROPERTY_ADDED",
                      "optional unrestricted property added")
