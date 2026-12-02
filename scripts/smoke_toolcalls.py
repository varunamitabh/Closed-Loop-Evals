"""`make smoke`: can the agent model emit valid tool calls? (roadmap step 0.4)

Sends 30 hand-written requests with the real 20 tool schemas. The gate is 27 schema-valid
calls, the same 90% as the original 18 of 20. A model that misses it is replaced before any
other work depends on it.
"""

from __future__ import annotations

import argparse
import json
import statistics

import httpx

from harness.agent.llm import chat
from harness.agent.smoke_cases import CASES, SYSTEM
from harness.config import RUNS_DIR, load_models
from harness.env.tool_schemas import TOOL_SCHEMAS, validate_call

GATE = 27


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", default="agent", help="entry in models.yaml to test")
    parser.add_argument("--cache", action="store_true", help="reuse stored answers")
    args = parser.parse_args()
    cfg = load_models()[args.role]

    rows = []
    with httpx.Client(timeout=cfg.timeout_s) as client:
        for i, (request, expected_tool, expected_args) in enumerate(CASES):
            messages = [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": request},
            ]
            result = chat(cfg, messages, TOOL_SCHEMAS, seed=i, use_cache=args.cache, client=client)
            call = result.tool_calls[0] if result.tool_calls else None
            if call is None:
                errors = ["no tool call"]
            elif call.malformed:
                errors = ["arguments were not a JSON object"]
            else:
                errors = validate_call(call.name, call.arguments)
            valid = not errors
            right_tool = call is not None and call.name == expected_tool
            right_args = (
                valid
                and right_tool
                and all(call.arguments.get(k) == v for k, v in expected_args.items())
            )
            rows.append(
                {
                    "case": i + 1,
                    "request": request,
                    "expected_tool": expected_tool,
                    "called": call.name if call else None,
                    "arguments": call.arguments if call else None,
                    "calls_in_turn": len(result.tool_calls),
                    "valid": valid,
                    "right_tool": right_tool,
                    "right_args": right_args,
                    "errors": errors,
                    "latency_s": result.latency_s,
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                }
            )
            mark = "ok  " if right_args else ("tool" if valid else "BAD ")
            note = "; ".join(errors) or ("" if right_args else f"called {call.name}")
            print(f"{i + 1:>2} {mark} {result.latency_s:>6.1f}s  {expected_tool:<17} {note}")

    n_valid = sum(r["valid"] for r in rows)
    n_tool = sum(r["right_tool"] for r in rows)
    n_args = sum(r["right_args"] for r in rows)
    median = statistics.median(r["latency_s"] for r in rows)
    passed = n_valid >= GATE
    print(
        f"\n{cfg.model}: schema-valid {n_valid}/20 (gate {GATE}), right tool {n_tool}/20, "
        f"right arguments {n_args}/20, median {median:.1f}s per call"
    )
    print("GATE PASSED" if passed else "GATE FAILED: try another model in models.yaml")

    RUNS_DIR.mkdir(exist_ok=True)
    out = RUNS_DIR / f"smoke_{cfg.model.replace(':', '_').replace('/', '_')}.json"
    summary = {
        "model": cfg.model,
        "valid": n_valid,
        "right_tool": n_tool,
        "right_args": n_args,
        "median_latency_s": median,
        "passed": passed,
    }
    out.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2))
    print(f"details: {out.relative_to(RUNS_DIR.parent)}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
