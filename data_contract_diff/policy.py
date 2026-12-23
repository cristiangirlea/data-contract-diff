"""Turn findings into a verdict under a named policy.

A policy never changes the findings. It only decides what each severity means
for the verdict, so every severity must be listed, including unknown.
"""

from .compare import BREAKING, COMPATIBLE, UNKNOWN

PASS = "pass"
FAIL = "fail"
INCONCLUSIVE = "inconclusive"

DEFAULT_POLICY = "backward"
POLICIES = {
    # Old data must be accepted by the new schema.
    "backward": {BREAKING: FAIL, UNKNOWN: INCONCLUSIVE, COMPATIBLE: PASS},
    # Any finding fails, even one between schemas that accept the same values,
    # such as an unrestricted property declared in an open object.
    "strict": {BREAKING: FAIL, UNKNOWN: FAIL, COMPATIBLE: FAIL},
}


def evaluate(policy, findings):
    """Return the most severe verdict; no findings always pass."""
    verdicts = {POLICIES[policy][finding.status] for finding in findings}
    return next((v for v in (FAIL, INCONCLUSIVE) if v in verdicts), PASS)
