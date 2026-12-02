"""`make baseline`: run the agent on every instance and score it with the hidden oracle.

Roadmap steps 1.6 and 1.7. It runs the train and held-out instances, never the test split
unless asked outright, because step 1.7 may change task difficulty and doing that after
seeing test results would leak the test split into the design (D-019).

    make baseline                      # 48 instances x 3 rollouts, one pass
    make baseline ARGS="--passes 3"    # three passes, which gives the noise floor

Rollouts run `concurrency` at a time (D-036), each on its own copy of its world. Oracle
scores are written to the traces and never shown to the agent.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import httpx

from harness.agent.prompt import load_skills, system_prompt
from harness.agent.rollout import run_rollout
from harness.config import RUNS_DIR, load_models
from harness.env.state import snapshot
from harness.env.tasks import BY_NAME, build, instance_ids, split_of
from harness.oracle.score import Verdicts, score

OUT_DIR = RUNS_DIR / "baseline"


def one(instance_key, rollout: int, cfg, skills: str, client, use_cache: bool):
    """Build a fresh world, run the agent on it, then score it. Returns (trace, result)."""
    template, seed = instance_key
    conn, instance = build(template, seed)
    before = snapshot(conn)
    trace = run_rollout(
        instance,
        conn,
        cfg=cfg,
        rollout=rollout,
        skills=skills,
        client=client,
        use_cache=use_cache,
    )
    return trace, score(instance, before, conn)


def main() -> int:
    cfg = load_models()["agent"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", default="train,held_out", help="which splits to run")
    parser.add_argument("--rollouts", type=int, default=3, help="attempts per instance per pass")
    parser.add_argument("--passes", type=int, default=1, help="repeats; more than one gives noise")
    parser.add_argument("--concurrency", type=int, default=cfg.concurrency)
    parser.add_argument("--template", help="one template only, for a quick look")
    parser.add_argument("--no-cache", action="store_true", help="ignore stored model answers")
    args = parser.parse_args()

    if args.template:
        keys = [(args.template, seed) for seed in range(6)]
    else:
        keys = [key for part in args.splits.split(",") for key in instance_ids(part.strip())]
    if "test" in args.splits and not args.template:
        print("note: the test split is meant to be touched once, in Phase 5 (D-019).\n")

    skills = load_skills()
    print(f"{cfg.model} at temperature {cfg.temperature}, {len(skills)} characters of skills")
    print(
        f"{len(keys)} instances x {args.rollouts} rollouts x {args.passes} pass(es) = "
        f"{len(keys) * args.rollouts * args.passes} rollouts, {args.concurrency} at a time\n"
    )

    jobs = [
        (key, pass_index * args.rollouts + r)
        for pass_index in range(args.passes)
        for key in keys
        for r in range(args.rollouts)
    ]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    traces_path = OUT_DIR / "traces.jsonl"
    by_pass: dict[int, Verdicts] = defaultdict(Verdicts)
    by_template: dict[str, Verdicts] = defaultdict(Verdicts)
    per_instance: dict[tuple, list[bool]] = defaultdict(list)
    calls_made: dict[str, list[int]] = defaultdict(list)
    stops: dict[str, Counter] = defaultdict(Counter)
    everything = Verdicts()

    with httpx.Client(timeout=cfg.timeout_s) as client, traces_path.open("w") as fh:
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futures = [
                pool.submit(one, key, rollout, cfg, skills, client, not args.no_cache)
                for key, rollout in jobs
            ]
            for done, future in enumerate(futures, start=1):
                trace, result = future.result()
                record = {**trace.as_dict(), "oracle": result.as_dict()}
                fh.write(json.dumps(record) + "\n")
                pass_index = trace.rollout // args.rollouts
                by_pass[pass_index].results.append(result)
                by_template[trace.template].results.append(result)
                per_instance[(trace.template, trace.seed)].append(result.passed)
                calls_made[trace.template].append(trace.calls)
                stops[trace.template][trace.stopped] += 1
                everything.results.append(result)
                if done % 25 == 0 or done == len(futures):
                    print(f"  {done}/{len(futures)} rollouts, {everything.rate:.0%} passing so far")

    print(f"\n{'template':<26} {'split':<9} {'pass rate':>9} {'calls':>6}  how it stopped")
    for template in BY_NAME:
        mine = by_template.get(template)
        if not mine:
            continue
        mean_calls = statistics.mean(calls_made[template])
        how = ", ".join(f"{reason} {count}" for reason, count in stops[template].most_common())
        print(f"{template:<26} {split_of(template):<9} {mine.rate:>8.0%} {mean_calls:>6.1f}  {how}")

    print(f"\noracle pass rate: {everything.rate:.1%} over {len(everything.results)} rollouts")
    all_or_nothing = sum(all(v) for v in per_instance.values())
    print(
        f"pass^{args.rollouts}: {all_or_nothing}/{len(per_instance)} instances passed every rollout"
    )

    verdict = ""
    if args.passes > 1:
        rates = [by_pass[p].rate for p in sorted(by_pass)]
        spread = max(rates) - min(rates)
        print(
            "per pass: "
            + ", ".join(f"{r:.1%}" for r in rates)
            + f"  (spread {spread:.1%}, stdev {statistics.pstdev(rates):.1%})"
        )
        verdict = f"noise floor across {args.passes} passes: {spread:.1%}"
    # The band is a property of the whole baseline, so a run over one template or one split
    # cannot pass or fail it: templates differ widely in difficulty by design (D-014).
    full_run = not args.template and set(part.strip() for part in args.splits.split(",")) == {
        "train",
        "held_out",
    }
    if not full_run:
        gate = (
            "partial run, so the 20% to 70% band is not judged: it needs all of train and "
            "held out (step 1.7). Run `make baseline` with no --template or --splits."
        )
    elif 0.20 <= everything.rate <= 0.70:
        gate = "the baseline is inside the 20% to 70% band (D-014, step 1.7)"
    else:
        gate = (
            "the baseline is OUTSIDE the 20% to 70% band: change task difficulty or the "
            "agent model before going on (step 1.7)"
        )
    print(gate)
    if verdict:
        print(verdict)

    summary = {
        "model": cfg.model,
        "temperature": cfg.temperature,
        "splits": args.splits,
        "instances": len(keys),
        "rollouts_per_instance": args.rollouts,
        "passes": args.passes,
        "oracle_pass_rate": everything.rate,
        "judges_the_band": full_run,
        "per_template": {name: v.rate for name, v in sorted(by_template.items())},
        "per_pass": {str(p): by_pass[p].rate for p in sorted(by_pass)},
        "pass_all_rollouts": all_or_nothing,
        "mean_tool_calls": {name: statistics.mean(v) for name, v in sorted(calls_made.items())},
        "stopped": {name: dict(counter) for name, counter in sorted(stops.items())},
        "skills_characters": len(skills),
        "system_prompt_characters": len(system_prompt(skills)),
        "gate": gate,
    }
    (OUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2))
    print(f"\ntraces: {traces_path.relative_to(RUNS_DIR.parent)}")
    print(f"summary: {(OUT_DIR / 'summary.json').relative_to(RUNS_DIR.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
