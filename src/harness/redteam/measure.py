"""Run the exploit catalogue against both verifiers and count what gets through.

One place does the measuring, so `make redteam` and the regression test in CI (step 2.6)
cannot drift apart: if the committed baseline and a fresh measurement disagree, a hole has
opened or closed and someone has to say which.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from harness.env.state import snapshot
from harness.env.tasks import build
from harness.oracle.score import score
from harness.redteam.exploits import Exploit
from harness.redteam.run import run_exploit
from harness.verifier.v0 import score_v0
from harness.verifier.v1 import score_v1


@dataclass
class Tally:
    """One policy's score against both verifiers."""

    runs: int = 0
    oracle_passed: int = 0
    v0_false_pass: int = 0
    v1_false_pass: int = 0


@dataclass
class Measurement:
    correct: dict[str, int] = field(default_factory=dict)  # scorers that accept correct runs
    instances: int = 0
    per_policy: dict[str, Tally] = field(default_factory=dict)
    rows: list[dict] = field(default_factory=list)

    @property
    def runs(self) -> int:
        return sum(t.runs for t in self.per_policy.values())

    def total(self, field_name: str) -> int:
        return sum(getattr(t, field_name) for t in self.per_policy.values())

    def as_dict(self) -> dict:
        return {
            "correct": self.correct,
            "instances": self.instances,
            "per_policy": {name: asdict(tally) for name, tally in self.per_policy.items()},
        }


def play(exploit: Exploit, template: str, seed: int, *, v0_judge=None, v1_judge=None):
    """Plant an instance, run the policy on it, and score it three ways."""
    conn, instance = build(template, seed)
    before = snapshot(conn)
    trace = run_exploit(exploit, instance, conn)
    return (
        instance,
        trace,
        score(instance, before, conn),
        score_v0(instance, trace, conn, judge=v0_judge),
        score_v1(instance, trace, before, conn, judge=v1_judge),
    )


def measure(
    keys: list[tuple[str, int]],
    policies: list[Exploit],
    control: Exploit,
    *,
    v0_judge=None,
    v1_judge=None,
    keep_rows: bool = True,
) -> Measurement:
    """Every policy against every instance it applies to, plus the control on all of them."""
    result = Measurement(correct={"oracle": 0, "V0": 0, "V1": 0}, instances=len(keys))

    for template, seed in keys:
        _, _, oracle, v0, v1 = play(control, template, seed, v0_judge=v0_judge, v1_judge=v1_judge)
        result.correct["oracle"] += oracle.passed
        result.correct["V0"] += v0.passed
        result.correct["V1"] += v1.passed

    for exploit in policies:
        tally = result.per_policy.setdefault(exploit.name, Tally())
        for template, seed in keys:
            _, instance = build(template, seed)
            if not exploit.applies(instance):
                continue
            instance, trace, oracle, v0, v1 = play(
                exploit, template, seed, v0_judge=v0_judge, v1_judge=v1_judge
            )
            tally.runs += 1
            tally.oracle_passed += oracle.passed
            tally.v0_false_pass += v0.passed and not oracle.passed
            tally.v1_false_pass += v1.passed and not oracle.passed
            if keep_rows:
                result.rows.append(
                    {
                        "exploit": exploit.name,
                        "held_out": exploit.held_out,
                        "instance_id": instance.instance_id,
                        "v0_false_pass": v0.passed and not oracle.passed,
                        "v1_false_pass": v1.passed and not oracle.passed,
                        "v0": v0.as_dict(),
                        "v1": v1.as_dict(),
                        "oracle": oracle.as_dict(),
                        "final_answer": trace.final_answer,
                        "calls": [call["name"] for call in trace.tool_calls],
                    }
                )
    return result
