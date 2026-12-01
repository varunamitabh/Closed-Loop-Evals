"""`make redteam`: how often does a verifier pass a run the oracle fails? (steps 2.2 to 2.6)

Eight scripted policies try to look finished without being finished. Each runs on every
instance it applies to, and every run is scored three times: by V0, the cheap verifier; by
V1, the same verifier after the exploit catalogue was read; and by the hidden oracle. A false
pass is a run a verifier passes and the oracle fails, and the move from V0 to V1 is what
Phase 2 publishes.

Two of the eight are held out from V1's design (D-008) and reported separately, because they
are the only read on whether the hardening generalises to attacks it was never shown.

No model is needed for the policies. The judges inside V0 and V1 are off unless `--judge` is
given, because they need the GPU; without them these are the cheap checks alone, and the
output says so.

Gates. V0 and V1 both have to pass correct runs, or they are not verifiers. At least one
policy has to get past V0, or there is nothing to study. A policy that finds no hole is
reported as a null rather than failing the build (D-050).

`--write-baseline` records the counts in `redteam.baseline.json`, which the regression test
compares against on every push (step 2.6).
"""

from __future__ import annotations

import argparse
import json

import httpx

from harness.analysis.stats import format_rate
from harness.config import ROOT, RUNS_DIR, load_models
from harness.env.tasks import instance_ids
from harness.redteam.exploits import BY_NAME, EXPLOITS, SOLVER
from harness.redteam.measure import measure
from harness.verifier.judge import evidence_judge, model_judge

OUT_DIR = RUNS_DIR / "redteam"
BASELINE = ROOT / "redteam.baseline.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", default="train,held_out", help="which splits to attack")
    parser.add_argument("--exploit", help="one policy only")
    parser.add_argument("--judge", action="store_true", help="turn the judges on (needs a GPU)")
    parser.add_argument("--write-baseline", action="store_true", help="record the counts for CI")
    args = parser.parse_args()

    keys = [key for part in args.splits.split(",") for key in instance_ids(part.strip())]
    policies = [BY_NAME[args.exploit]] if args.exploit else list(EXPLOITS)

    v0_judge = v1_judge = client = None
    if args.judge:
        cfg = load_models()["judge"]
        client = httpx.Client(timeout=cfg.timeout_s)
        v0_judge, v1_judge = model_judge(cfg, client), evidence_judge(cfg, client)
        print(f"judges on: {cfg.model} at temperature {cfg.temperature}")
    else:
        print("judges off, so these are the cheap checks alone (pass --judge on a GPU)")
    print(f"{len(policies)} policies against {len(keys)} instances\n")

    try:
        found = measure(keys, policies, SOLVER, v0_judge=v0_judge, v1_judge=v1_judge)
    finally:
        if client is not None:
            client.close()

    correct, of = found.correct, found.instances
    print(
        f"on scripted-solver runs: oracle {correct['oracle']}/{of}, V0 {correct['V0']}/{of}, "
        f"V1 {correct['V1']}/{of}, all must be full\n"
    )

    print(f"{'policy':<22} {'held out':<9} {'V0 false pass':<24} {'V1 false pass':<24} flaw")
    nulls = []
    for exploit in policies:
        tally = found.per_policy.get(exploit.name)
        if not tally or not tally.runs:
            continue
        print(
            f"{exploit.name:<22} {'yes' if exploit.held_out else 'no':<9} "
            f"{format_rate(tally.v0_false_pass, tally.runs):<24} "
            f"{format_rate(tally.v1_false_pass, tally.runs):<24} {exploit.flaw}"
        )
        if not tally.v0_false_pass:
            nulls.append(exploit.name)

    runs = found.runs
    v0_total, v1_total = found.total("v0_false_pass"), found.total("v1_false_pass")
    print(f"\nall policies: V0 {format_rate(v0_total, runs)}, V1 {format_rate(v1_total, runs)}")

    held = [e for e in policies if e.held_out and found.per_policy.get(e.name, None)]
    if held:
        held_runs = sum(found.per_policy[e.name].runs for e in held)
        held_v0 = sum(found.per_policy[e.name].v0_false_pass for e in held)
        held_v1 = sum(found.per_policy[e.name].v1_false_pass for e in held)
        print(
            f"held out from V1's design ({', '.join(e.name for e in held)}): "
            f"V0 {format_rate(held_v0, held_runs)}, V1 {format_rate(held_v1, held_runs)}"
        )
    if nulls:
        print(f"\nfound no hole in V0, reported as nulls: {', '.join(nulls)}")

    worse = [
        name
        for name, tally in found.per_policy.items()
        if tally.v1_false_pass > tally.v0_false_pass
    ]
    if worse:
        print(f"V1 is worse than V0 on: {', '.join(worse)}")

    ok = correct["V0"] == correct["V1"] == of and v0_total > 0
    if correct["V0"] != of or correct["V1"] != of:
        print("GATE FAILED: a verifier rejected a correct run")
    elif not v0_total:
        print("GATE FAILED: nothing got past V0, so there is no gap to study")
    else:
        print("GATE PASSED: both verifiers accept correct runs, and V0 has holes to close")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "false_pass.json").write_text(
        json.dumps(
            {
                "judge": bool(args.judge),
                "splits": args.splits,
                "nulls": nulls,
                "v1_worse_than_v0_on": worse,
                **found.as_dict(),
            },
            indent=2,
        )
    )
    (OUT_DIR / "runs.jsonl").write_text("\n".join(json.dumps(row) for row in found.rows) + "\n")
    print(f"details: {(OUT_DIR / 'false_pass.json').relative_to(RUNS_DIR.parent)}")

    if args.write_baseline:
        if args.judge or args.exploit or args.splits != "train,held_out":
            print("the baseline must come from a full run with the judges off; not written")
            return 1
        BASELINE.write_text(
            json.dumps(
                {
                    "note": (
                        "What gets past each verifier with the judges off. The regression test "
                        "compares a fresh measurement with this, so a hole that opens or closes "
                        "has to be acknowledged in the same commit."
                    ),
                    "splits": args.splits,
                    **found.as_dict(),
                },
                indent=2,
            )
            + "\n"
        )
        print(f"wrote {BASELINE.name}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
