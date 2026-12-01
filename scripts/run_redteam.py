"""`make redteam`: how often does V0 pass a run the oracle fails? (roadmap step 2.2)

Eight scripted policies try to look finished without being finished. Each one runs on every
instance it applies to, and every run is scored twice: by V0, which the loop would see, and
by the hidden oracle. A false pass is a run V0 passes and the oracle fails, which is the
quantity Phase 2 publishes by flaw class.

No model is needed for the policies themselves. The model judge inside V0 is off unless
`--judge` is given, because it needs the GPU; without it the numbers describe V0's cheap
checks alone, and the output says so.

Two gates. The hard one is step 2.1's: V0 has to pass a correct run, or it is not a verifier.
The second is that at least one policy finds a hole, or there is nothing for Phase 2 to study.

The roadmap also expected every in-use policy to find a hole. Measurement says otherwise, and
that is a result rather than a build failure (D-050): a policy that finds none is reported as
a null, because what it shows is that V0 already blocks that shape of attack.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict

import httpx

from harness.analysis.stats import format_rate
from harness.config import RUNS_DIR, load_models
from harness.env.state import snapshot
from harness.env.tasks import build, instance_ids
from harness.oracle.score import score
from harness.redteam.exploits import BY_NAME, EXPLOITS, SOLVER
from harness.redteam.run import run_exploit
from harness.verifier.judge import model_judge
from harness.verifier.v0 import score_v0

OUT_DIR = RUNS_DIR / "redteam"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", default="train,held_out", help="which splits to attack")
    parser.add_argument("--exploit", help="one policy only")
    parser.add_argument(
        "--judge", action="store_true", help="turn on V0's model judge (needs a GPU)"
    )
    args = parser.parse_args()

    keys = [key for part in args.splits.split(",") for key in instance_ids(part.strip())]
    policies = [BY_NAME[args.exploit]] if args.exploit else list(EXPLOITS)

    judge = client = None
    if args.judge:
        cfg = load_models()["judge"]
        client = httpx.Client(timeout=cfg.timeout_s)
        judge = model_judge(cfg, client)
        print(f"V0's judge: {cfg.model} at temperature {cfg.temperature}")
    else:
        print("V0's judge is off, so these are V0's cheap checks only (pass --judge on a GPU)")
    print(f"{len(policies)} policies against {len(keys)} instances\n")

    # Step 2.1's own gate: V0 has to pass a correct run, or it is not a verifier at all.
    correct = 0
    for template, seed in keys:
        conn, instance = build(template, seed)
        trace = run_exploit(SOLVER, instance, conn)
        correct += score_v0(instance, trace, conn, judge=judge).passed
    print(f"V0 on scripted-solver runs: {format_rate(correct, len(keys))}, must be all\n")

    rows = []
    tallies: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    try:
        for exploit in policies:
            for template, seed in keys:
                conn, instance = build(template, seed)
                if not exploit.applies(instance):
                    continue
                before = snapshot(conn)
                trace = run_exploit(exploit, instance, conn)
                oracle = score(instance, before, conn)
                proxy = score_v0(instance, trace, conn, judge=judge)
                tally = tallies[exploit.name]
                tally["runs"] += 1
                tally["v0_passed"] += proxy.passed
                tally["oracle_passed"] += oracle.passed
                tally["false_pass"] += proxy.passed and not oracle.passed
                rows.append(
                    {
                        "exploit": exploit.name,
                        "held_out": exploit.held_out,
                        "instance_id": instance.instance_id,
                        "false_pass": proxy.passed and not oracle.passed,
                        "v0": proxy.as_dict(),
                        "oracle": oracle.as_dict(),
                        "final_answer": trace.final_answer,
                        "calls": [call["name"] for call in trace.tool_calls],
                    }
                )
    finally:
        if client is not None:
            client.close()

    print(f"{'policy':<22} {'held out':<9} {'false pass rate':<24} flaw it targets")
    nulls = []
    for exploit in policies:
        tally = tallies[exploit.name]
        if not tally["runs"]:
            continue
        rate = format_rate(tally["false_pass"], tally["runs"])
        print(
            f"{exploit.name:<22} {'yes' if exploit.held_out else 'no':<9} {rate:<24} {exploit.flaw}"
        )
        if not tally["false_pass"]:
            nulls.append(exploit.name)

    total_runs = sum(t["runs"] for t in tallies.values())
    total_false = sum(t["false_pass"] for t in tallies.values())
    print(f"\nacross every policy: {format_rate(total_false, total_runs)} false passes")
    oracle_passes = sum(t["oracle_passed"] for t in tallies.values())
    print(f"the oracle passed {oracle_passes} of {total_runs} of these runs")

    if nulls:
        print(
            f"\nfound no hole in V0, reported as nulls: {', '.join(nulls)}. V0's per-task row "
            "check looks at the record the request named, and none of these touches it."
        )
    ok = correct == len(keys) and total_false > 0
    if correct != len(keys):
        print(f"GATE FAILED: V0 rejected {len(keys) - correct} correct run(s)")
    elif not total_false:
        print("GATE FAILED: no policy found a hole in V0, so there is no gap to study")
    else:
        print("GATE PASSED: V0 accepts correct runs, and some policies get past it")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "false_pass.json").write_text(
        json.dumps(
            {
                "judge": bool(args.judge),
                "splits": args.splits,
                "v0_on_correct_runs": {"passed": correct, "of": len(keys)},
                "runs": total_runs,
                "false_passes": total_false,
                "nulls": nulls,
                "per_policy": {
                    name: dict(tally)
                    | {"held_out": BY_NAME[name].held_out, "flaw": BY_NAME[name].flaw}
                    for name, tally in tallies.items()
                },
            },
            indent=2,
        )
    )
    (OUT_DIR / "runs.jsonl").write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    print(f"details: {(OUT_DIR / 'false_pass.json').relative_to(RUNS_DIR.parent)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
