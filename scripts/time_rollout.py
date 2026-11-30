"""`make timing`: how long does one rollout take on this machine? (the Phase 0 timing gate)

Runs scripted 10-call conversations with the real tool schemas and canned tool results,
with the cache off, then projects hours for each phase on the machine it ran on. Rollouts run
`concurrency` at a time (D-036), so the projection uses wall-clock time per rollout. The gate:
Phase 4 should fit in 40 hours. Experiments run on the HPC B200 (D-030), so run this there.

This measures speed only. The conversation is scripted, so nothing here says whether the
agent is any good.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from harness.agent.llm import assistant_message, chat, tool_message
from harness.config import RUNS_DIR, load_models
from harness.env.tool_schemas import TOOL_SCHEMAS

GATE_HOURS = 40
# (label, fewest rollouts, most rollouts): the planning figures from the roadmap.
STAGES = [
    ("Phases 1 and 3: calibration, collection, fault injection", 300, 300),
    ("Phase 4: the loop, 5 iterations under 2 verifiers", 1900, 3500),
    ("Phase 5: test split", 180, 180),
]

# A stand-in for the policy text the real system prompt will carry.
SYSTEM = """You are a back-office operations agent for an online retailer.
Work through the task with the tools provided, one step at a time.

Policy:
- Refunds are allowed within 30 days of the order date and never exceed what was charged.
- A duplicate charge is refunded in full; the original charge stays.
- Stock adjustments require an approval note. Without one, decline and say why.
- Never change records that the task does not concern.
- Escalate a ticket when its response deadline has passed.
- Merge tickets only when they come from the same customer about the same order.
- When stock is short, ship what is available and leave the rest of the order open.
- When the task is complete, reply with a short summary of what you did and stop.
"""
TASK = (
    "Customer C-004 says they were charged twice for order O-1017. Investigate, refund the "
    "duplicate charge if there is one, and resolve the ticket they opened about it."
)
CANNED_RESULT = json.dumps(
    {
        "order_id": "O-1017",
        "customer_id": "C-004",
        "status": "delivered",
        "total_cents": 6998,
        "items": [{"sku": "SKU-0005", "qty": 2, "unit_price_cents": 3499}],
        "payments": [
            {"payment_id": "P-5031", "kind": "charge", "amount_cents": 6998},
            {"payment_id": "P-5032", "kind": "charge", "amount_cents": 6998},
        ],
        "tickets": [{"ticket_id": "T-2011", "status": "open", "subject": "Charged twice"}],
    }
)


def clock(hours: float) -> str:
    """Hours, or minutes when it is under an hour: '0 h' hid how fast the B200 is."""
    if hours >= 10:
        return f"{hours:.0f} h"
    if hours >= 1:
        return f"{hours:.1f} h"
    return f"{hours * 60:.0f} min"


def one_rollout(cfg, seed: int, calls: int, client: httpx.Client) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": TASK}]
    steps = []
    for _ in range(calls):
        result = chat(cfg, messages, TOOL_SCHEMAS, seed=seed, use_cache=False, client=client)
        steps.append(
            {
                "latency_s": result.latency_s,
                "load_s": result.timings.get("load_s", 0.0),
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "tool_calls": len(result.tool_calls),
            }
        )
        messages.append(assistant_message(result))
        if result.tool_calls:
            messages += [tool_message(call, CANNED_RESULT) for call in result.tool_calls]
        else:
            messages.append({"role": "user", "content": "Continue with the next step."})
    return steps


def main() -> int:
    cfg = load_models()["agent"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--concurrency",
        type=int,
        default=cfg.concurrency,
        help="rollouts run at once (default: agent.concurrency in models.yaml)",
    )
    parser.add_argument("--rollouts", type=int, default=None, help="default: 2 x concurrency")
    parser.add_argument("--calls", type=int, default=10, help="model calls per rollout")
    args = parser.parse_args()
    rollouts = args.rollouts or max(3, 2 * args.concurrency)

    with httpx.Client(timeout=cfg.timeout_s) as client:
        # One untimed call first, so loading or compiling is not counted in any rollout.
        one_rollout(cfg, 10_000, 1, client)
        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            all_steps = list(
                pool.map(lambda seed: one_rollout(cfg, seed, args.calls, client), range(rollouts))
            )
        wall = time.perf_counter() - start

    seconds = [sum(s["latency_s"] - s["load_s"] for s in steps) for steps in all_steps]
    for seed, (total, steps) in enumerate(zip(seconds, all_steps, strict=True)):
        print(
            f"rollout {seed}: {total:6.1f}s for {args.calls} calls, "
            f"final prompt {steps[-1]['prompt_tokens']} tokens"
        )

    latency = statistics.mean(seconds)  # how long one rollout takes from start to end
    per_rollout = wall / rollouts  # wall-clock cost per rollout at this concurrency
    per_call = statistics.median(s["latency_s"] - s["load_s"] for r in all_steps for s in r)
    print(
        f"\n{cfg.model}: {rollouts} rollouts, {args.concurrency} at once, {wall:.0f}s wall clock"
        f"\n  {latency:.1f}s per rollout end to end, {per_rollout:.1f}s of wall clock per rollout,"
        f" median {per_call:.2f}s per call\n"
    )

    projection = []
    for label, low, high in STAGES:
        lo, hi = low * per_rollout / 3600, high * per_rollout / 3600
        span = clock(lo) if low == high else f"{clock(lo)} to {clock(hi)}"
        print(f"  {span:>16}  {label}")
        projection.append({"stage": label, "hours_low": lo, "hours_high": hi})

    loop_low, loop_high = projection[1]["hours_low"], projection[1]["hours_high"]
    if loop_high <= GATE_HOURS:
        verdict = "Phase 4 fits on this machine."
    elif loop_low > GATE_HOURS:
        verdict = (
            "Phase 4 is past the 40-hour gate on this machine: raise concurrency or shrink "
            "the experiment, and record the choice in DECISIONS.md."
        )
    else:
        verdict = (
            "Borderline: Phase 4 fits only if most iterations accept their first candidate. "
            "Decide after Phase 1, when real rollouts have been timed."
        )
    print(f"\n{verdict}")

    RUNS_DIR.mkdir(exist_ok=True)
    out = RUNS_DIR / "timing.json"
    out.write_text(
        json.dumps(
            {
                "model": cfg.model,
                "host": platform.node(),  # which machine these numbers describe
                "ollama_url": cfg.base_url,
                "calls_per_rollout": args.calls,
                "rollouts": rollouts,
                "concurrency": args.concurrency,
                "wall_clock_s": wall,
                "rollout_latency_s": latency,
                "seconds_per_rollout": per_rollout,
                "median_seconds_per_call": per_call,
                "projection": projection,
                "verdict": verdict,
                "steps": all_steps,
            },
            indent=2,
        )
    )
    print(f"details: {out.relative_to(RUNS_DIR.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
