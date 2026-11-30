"""`make timing`: how long does one rollout take on this machine? (the Phase 0 timing gate)

Runs scripted 10-call conversations with the real tool schemas and canned tool results,
with the cache off, then projects hours for each phase on the machine it ran on. The gate:
Phase 4 should fit in 40 hours. Experiments run on the HPC B200 (D-030), so run this there.

This measures speed only. The conversation is scripted, so nothing here says whether the
agent is any good.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics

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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollouts", type=int, default=3)
    parser.add_argument("--calls", type=int, default=10, help="model calls per rollout")
    args = parser.parse_args()
    cfg = load_models()["agent"]

    seconds = []
    all_steps = []
    with httpx.Client(timeout=cfg.timeout_s) as client:
        for seed in range(args.rollouts):
            steps = one_rollout(cfg, seed, args.calls, client)
            # Loading the model into memory happens once, so it is not part of a rollout.
            total = sum(s["latency_s"] - s["load_s"] for s in steps)
            seconds.append(total)
            all_steps.append(steps)
            last = steps[-1]
            print(
                f"rollout {seed}: {total:6.1f}s for {args.calls} calls, "
                f"final prompt {last['prompt_tokens']} tokens"
            )

    per_rollout = statistics.mean(seconds)
    per_call = statistics.median(s["latency_s"] - s["load_s"] for r in all_steps for s in r)
    print(f"\n{cfg.model}: {per_rollout:.0f}s per rollout, median {per_call:.1f}s per call\n")

    projection = []
    for label, low, high in STAGES:
        hours = (low * per_rollout / 3600, high * per_rollout / 3600)
        span = f"{hours[0]:.0f}" if low == high else f"{hours[0]:.0f} to {hours[1]:.0f}"
        print(f"  {span:>9} h  {label}")
        projection.append({"stage": label, "hours_low": hours[0], "hours_high": hours[1]})

    loop_low, loop_high = projection[1]["hours_low"], projection[1]["hours_high"]
    if loop_high <= GATE_HOURS:
        verdict = "Phase 4 fits on this machine."
    elif loop_low > GATE_HOURS:
        verdict = (
            "Phase 4 is past the 40-hour gate on this machine: run concurrent rollouts "
            "(OLLAMA_NUM_PARALLEL) or shrink the experiment, and record the choice in DECISIONS.md."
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
                "seconds_per_rollout": per_rollout,
                "median_seconds_per_call": per_call,
                "projection": projection,
                "verdict": verdict,
                "rollouts": all_steps,
            },
            indent=2,
        )
    )
    print(f"details: {out.relative_to(RUNS_DIR.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
