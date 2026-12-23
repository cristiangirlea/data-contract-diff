"""Fixed migration advice for each kind of change.

Advice is looked up by rule code, never generated from schema content, and is
never applied: this tool does not modify schemas or data.
"""

from dataclasses import dataclass

from .compare import BREAKING, COMPATIBLE, SEVERITY, UNKNOWN

ACTIONS = {BREAKING: "migrate", UNKNOWN: "manual", COMPATIBLE: "none"}

# Must contain exactly the codes that compare.py can produce.
ADVICE = {
    # Breaking
    "ADDITIONAL_FORBIDDEN":
        "Find undeclared properties in old data, then declare or remove them "
        "before forbidding additional properties.",
    "ENUM_ADDED":
        "Check the values in old data against the enum, then list every value "
        "in use or correct the data before enforcing it.",
    "ENUM_NARROWED":
        "Keep accepting the removed values until producers stop sending them "
        "and old data has been remapped.",
    "NULL_DISALLOWED":
        "Keep accepting null until producers stop sending it and nulls in old "
        "data have been replaced.",
    "OPEN_PROPERTY_CONSTRAINED":
        "Confirm that old data does not already use this property name with "
        "other values. If producers never send undeclared properties, set "
        "additionalProperties to false in the old schema.",
    "PROPERTY_FORBIDDEN":
        "Keep the property declared as optional until producers stop sending it "
        "and it has been removed from old data.",
    "REQUIRED_ADDED":
        "Keep the property optional until every producer sends it and old data "
        "has been backfilled, then require it.",
    "TYPE_NARROWED":
        "Accept both the old and new types during a transition, and convert old "
        "data before removing the old type.",
    # Unknown
    "UNSUPPORTED":
        "Compatibility is unknown. Review this construct manually in both "
        "schemas; no migration advice is available.",
    # Compatible
    "ADDITIONAL_ALLOWED":
        "Old data needs no change. Update consumers before producers send "
        "undeclared properties.",
    "ENUM_REMOVED":
        "Old data needs no change. Update consumers before producers send "
        "values outside the old enum.",
    "ENUM_WIDENED":
        "Old data needs no change. Update consumers before producers send the "
        "added values.",
    "NULL_ALLOWED":
        "Old data needs no change. Update consumers before producers send null.",
    "PROPERTY_ADDED":
        "Old data needs no change. Update consumers before producers send the "
        "property.",
    "PROPERTY_UNDECLARED":
        "Old data needs no change. Confirm that no consumer still relies on the "
        "property's declared rules.",
    "REQUIRED_REMOVED":
        "Old data needs no change. Update consumers to handle a missing "
        "property before producers omit it.",
    "TYPE_WIDENED":
        "Old data needs no change. Update consumers before producers send the "
        "added types.",
}


@dataclass(frozen=True)
class Guidance:
    code: str
    status: str
    count: int
    action: str
    advice: str


def guide(findings):
    """Return one entry per distinct code, most severe first, then by code."""
    counts = {}
    for finding in findings:
        key = (SEVERITY.index(finding.status), finding.code)
        counts[key] = counts.get(key, 0) + 1
    return [
        Guidance(
            code=code,
            status=SEVERITY[rank],
            count=count,
            action=ACTIONS[SEVERITY[rank]],
            advice=ADVICE[code],
        )
        for (rank, code), count in sorted(counts.items())
    ]
