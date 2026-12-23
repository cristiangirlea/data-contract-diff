"""Strict JSON loading and parsing of the supported schema subset.

Three outcomes are kept apart:
* supported   -> represented exactly in ``Schema``
* unsupported -> recorded in ``Schema.unsupported`` (reported as unknown)
* malformed   -> ``InputError`` (the CLI exits with status 2)

Error messages never contain values taken from the input.
"""

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal

MAX_DEPTH = 100

# "number" is split into two disjoint atoms so that plain set operations give
# the right answer for integer/number changes.
_TYPE_ATOMS = {
    "null": {"null"},
    "boolean": {"boolean"},
    "object": {"object"},
    "string": {"string"},
    "integer": {"integer"},
    "number": {"integer", "fraction"},
    "array": {"array"},
}
ALL_ATOMS = frozenset().union(*_TYPE_ATOMS.values())

_CONSTRAINTS = {"type", "enum", "properties", "required", "additionalProperties"}
# These do not affect which values are accepted. Definitions are inert unless
# referenced, and every reference keyword is reported as unsupported.
_IGNORED = {
    "$schema", "$id", "$comment", "$defs", "definitions", "title",
    "description", "default", "examples", "deprecated", "readOnly", "writeOnly",
}
_PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class InputError(Exception):
    """Input is unreadable, is not strict JSON, or is a malformed schema."""


@dataclass(frozen=True)
class Schema:
    types: frozenset = ALL_ATOMS
    # Set of (atom, value) pairs already filtered by ``types``; None = no enum.
    enum: "frozenset | None" = None
    properties: dict = field(default_factory=dict)
    required: frozenset = frozenset()
    additional: bool = True
    unsupported: tuple = ()


def child_path(path, name):
    """Append a property name to a JSONPath, using ASCII-only output."""
    if _PLAIN_NAME.fullmatch(name):
        return f"{path}.{name}"
    return f"{path}[{json.dumps(name)}]"


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InputError("duplicate object key")
    return result


def _reject_constant(_name):
    raise InputError("NaN and Infinity are not valid JSON")


def _parse_decimal(text):
    try:
        return Decimal(text)
    except ArithmeticError:
        raise InputError("number out of supported range") from None


def load_json(data):
    """Decode strict JSON bytes. Non-integer literals become exact Decimals."""
    try:
        return json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
            parse_float=_parse_decimal,
        )
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8") from None
    except json.JSONDecodeError as exc:
        raise InputError(
            f"invalid JSON at line {exc.lineno} column {exc.colno}"
        ) from None
    except ValueError:  # e.g. Python's integer digit limit
        raise InputError("number out of supported range") from None
    except RecursionError:
        raise InputError("JSON is nested too deeply") from None


def atom_of(value):
    """Return the type atom of a value produced by ``load_json``."""
    if value is None:
        return "null"
    if isinstance(value, bool):  # before int: bool is a subclass of int
        return "boolean"
    if isinstance(value, str):
        return "string"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, Decimal):
        # 1.0 counts as an integer, as in JSON Schema draft 6 and later.
        return "integer" if value == value.to_integral_value() else "fraction"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    raise TypeError("value was not produced by load_json")


def describe_atoms(atoms):
    """Render type atoms as sorted, human-readable type names."""
    names = set(atoms)
    if {"integer", "fraction"} <= names:
        names -= {"integer", "fraction"}
        names.add("number")
    elif "fraction" in names:
        names.remove("fraction")
        names.add("non-integer number")
    return ", ".join(sorted(names))


def _parse_type(raw, path, unsupported):
    names = [raw] if isinstance(raw, str) else raw
    if not isinstance(names, list) or not names:
        raise InputError(f"{path}: 'type' must be a string or a non-empty array")
    if not all(isinstance(name, str) and name in _TYPE_ATOMS for name in names):
        raise InputError(f"{path}: 'type' contains an unknown type name")
    if len(set(names)) != len(names):
        raise InputError(f"{path}: 'type' contains duplicates")
    if "array" in names:
        unsupported.append("type 'array'")
    return frozenset().union(*(_TYPE_ATOMS[name] for name in names))


def _parse_enum(raw, path, types, unsupported):
    if not isinstance(raw, list) or not raw:
        raise InputError(f"{path}: 'enum' must be a non-empty array")
    if any(isinstance(value, (dict, list)) for value in raw):
        unsupported.append("object or array value in 'enum'")
        return None
    pairs = ((atom_of(value), value) for value in raw)
    return frozenset(pair for pair in pairs if pair[0] in types)


def parse_schema(raw, path="$", depth=0):
    """Parse decoded JSON into a ``Schema``; raise InputError if malformed."""
    if depth > MAX_DEPTH:
        raise InputError(f"schema is nested deeper than {MAX_DEPTH} levels")
    if isinstance(raw, bool):
        return Schema(unsupported=("boolean schema",))
    if not isinstance(raw, dict):
        raise InputError(f"{path}: schema must be a JSON object")

    unsupported = [
        f"keyword {json.dumps(key)}"
        for key in raw
        if key not in _CONSTRAINTS and key not in _IGNORED
    ]

    types = ALL_ATOMS
    if "type" in raw:
        types = _parse_type(raw["type"], path, unsupported)

    enum = None
    if "enum" in raw:
        enum = _parse_enum(raw["enum"], path, types, unsupported)

    required = raw.get("required", [])
    if not isinstance(required, list) or not all(
        isinstance(name, str) for name in required
    ):
        raise InputError(f"{path}: 'required' must be an array of strings")
    if len(set(required)) != len(required):
        raise InputError(f"{path}: 'required' contains duplicates")

    additional = raw.get("additionalProperties", True)
    if isinstance(additional, dict):
        unsupported.append("schema-valued 'additionalProperties'")
        additional = True
    elif not isinstance(additional, bool):
        raise InputError(
            f"{path}: 'additionalProperties' must be a boolean or a schema"
        )

    properties = raw.get("properties", {})
    if not isinstance(properties, dict):
        raise InputError(f"{path}: 'properties' must be an object")

    return Schema(
        types=types,
        enum=enum,
        properties={
            name: parse_schema(properties[name], child_path(path, name), depth + 1)
            for name in sorted(properties)
        },
        required=frozenset(required),
        additional=additional,
        unsupported=tuple(sorted(unsupported)),
    )


def iter_unsupported(schema, path="$"):
    """Yield (path, description) for every unsupported construct."""
    for description in schema.unsupported:
        yield path, description
    for name, child in schema.properties.items():
        yield from iter_unsupported(child, child_path(path, name))
