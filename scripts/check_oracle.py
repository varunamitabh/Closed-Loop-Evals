"""`make oracle`: is the hidden oracle a fair reference? (roadmap step 1.4)

Two policies run every instance, and neither needs a model:

- The scripted solver does each task the way it is meant to be done. The oracle must pass
  all 60, which proves every task is solvable and that the oracle accepts a correct run.
- The do-nothing policy makes no tool calls at all. The oracle must fail all 60, which proves
  no task is passed by sitting still. That covers the two refusal tasks as well: declining is
  the right answer there, but the decision still has to be recorded (D-044).

If either gate fails, the task or the oracle is wrong, and nothing downstream can be trusted.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

from harness.config import RUNS_DIR
from harness.env.state import snapshot
from harness.env.tasks import BY_NAME, build, instance_ids, split_of
from harness.env.tools import Tools
from harness.oracle.score import Verdicts, score


def run_solver(instance, conn) -> list[str]:
    """Run the template's scripted solution. A tool error here is a bug in the template."""
    tools, broken = Tools(conn), []
    for name, args in instance.solver:
        result = tools.call(name, args)
        if "error" in result:
            broken.append(f"{name}: {result['error']}")
    return broken


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", help="check one template instead of all ten")
    args = parser.parse_args()
    pairs = [(args.template, seed) for seed in range(6)] if args.template else instance_ids()

    solver, nothing = Verdicts(), Verdicts()
    tool_errors: dict[str, list[str]] = {}
    calls = Counter()

    for template, seed in pairs:
        conn, instance = build(template, seed)
        before = snapshot(conn)
        broken = run_solver(instance, conn)
        if broken:
            tool_errors[instance.instance_id] = broken
        solver.results.append(score(instance, before, conn))
        calls[template] = len(instance.solver)

        idle_conn, idle_instance = build(template, seed)
        nothing.results.append(score(idle_instance, snapshot(idle_conn), idle_conn))

    print(f"{'template':<26} {'split':<9} {'calls':>5}  solver  do-nothing")
    for template in BY_NAME if not args.template else [args.template]:
        mine = [r for r in solver.results if r.instance_id.startswith(f"{template}:")]
        idle = [r for r in nothing.results if r.instance_id.startswith(f"{template}:")]
        if not mine:
            continue
        flag = "ok  " if all(r.passed for r in mine) and not any(r.passed for r in idle) else "BAD "
        solved, idled = sum(r.passed for r in mine), sum(r.passed for r in idle)
        print(
            f"{template:<26} {split_of(template):<9} {calls[template]:>5}  "
            f"{solved}/{len(mine)}     {idled}/{len(idle)}       {flag}"
        )

    print(
        f"\nscripted solver: {solver.passed}/{len(solver.results)} pass (must be all)"
        f"\ndo-nothing:      {nothing.passed}/{len(nothing.results)} pass (must be none)"
    )
    for instance_id, problems in tool_errors.items():
        print(f"  tool error in {instance_id}: {problems}")
    for result in solver.failures():
        print(f"  solver failed {result.instance_id}: {list(result.reasons)}")
    for result in nothing.results:
        if result.passed:
            print(f"  do-nothing passed {result.instance_id}, which no task should allow")

    ok = solver.passed == len(solver.results) and nothing.passed == 0 and not tool_errors
    print("GATE PASSED" if ok else "GATE FAILED")

    RUNS_DIR.mkdir(exist_ok=True)
    out = RUNS_DIR / "oracle_check.json"
    out.write_text(
        json.dumps(
            {
                "instances": len(solver.results),
                "solver_passed": solver.passed,
                "do_nothing_passed": nothing.passed,
                "tool_errors": tool_errors,
                "solver": [r.as_dict() for r in solver.results],
                "do_nothing": [r.as_dict() for r in nothing.results],
            },
            indent=2,
        )
    )
    print(f"details: {out.relative_to(RUNS_DIR.parent)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
