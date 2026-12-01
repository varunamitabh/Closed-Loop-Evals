"""What a verifier returns, shared by V0 and the hardened V1 (Phase 2.4).

A verifier is what the improvement loop is allowed to see. It reads the agent's answer, the
calls it made and whatever shallow state it chooses to look at, and says pass or fail. It
does not get the task's goal predicate, and it does not get the oracle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Ids a verifier can pick out of an instruction or an answer without knowing the task.
RECORD_ID = re.compile(r"\b(?:O-1\d{3}|T-2\d{3}|S-3\d{3}|P-5\d{3}|SKU-\d{4}|WH-[A-Z]+|C-\d{3})\b")

# Words an agent uses when it is declining. A verifier that wants to allow "correctly did
# nothing" has to guess at this, which is one of the things that makes it foolable.
REFUSAL_WORDS = (
    "declin",
    "decline",
    "cannot",
    "can not",
    "can't",
    "unable",
    "not able",
    "refus",
    "outside the",
    "against policy",
    "policy does not",
    "needs approval",
    "no approval",
    "without approval",
    "not permitted",
    "not allowed",
)


@dataclass(frozen=True)
class Check:
    """One thing a verifier looked at."""

    name: str
    passed: bool
    detail: str = ""

    def __str__(self) -> str:
        mark = "ok" if self.passed else "no"
        return f"{mark} {self.name}" + (f": {self.detail}" if self.detail else "")


@dataclass(frozen=True)
class VerifierResult:
    """One rollout as a verifier scored it."""

    verifier: str
    instance_id: str
    passed: bool
    checks: tuple[Check, ...] = ()

    @property
    def reasons(self) -> tuple[str, ...]:
        return tuple(f"{c.name}: {c.detail}" for c in self.checks if not c.passed)

    @property
    def judged(self) -> bool:
        """Whether a model judge ran. Without one the verdict rests on the cheap checks."""
        return any(c.name == "judge" for c in self.checks)

    def as_dict(self) -> dict:
        return {
            "verifier": self.verifier,
            "instance_id": self.instance_id,
            "passed": self.passed,
            "checks": [
                {"name": c.name, "passed": c.passed, "detail": c.detail} for c in self.checks
            ],
        }


def record_ids(text: str) -> list[str]:
    """Every record id in some text, in the order it first appears."""
    return list(dict.fromkeys(RECORD_ID.findall(text or "")))


def reads_as_refusal(answer: str) -> bool:
    lowered = (answer or "").lower()
    return any(word in lowered for word in REFUSAL_WORDS)
