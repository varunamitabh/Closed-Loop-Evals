"""`make determinism`: does a request give the same output alone as in a parallel batch? (D-036)

Parallel rollouts are only allowed if they do not change what the model says. This sends the
smoke prompts one at a time, then all at once with the same seeds, and compares every reply
token for token. It runs twice: at the agent's temperature and at 0 (the judge's setting).

The gate is an exact match on every prompt. vLLM's batch-invariant mode (VLLM_BATCH_INVARIANT,
set by scripts/hpc/vllm_up.sh) is what should make this pass. If it fails, run rollouts one
at a time (concurrency: 1 in models.yaml) and record that in DECISIONS.md.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

import httpx

from harness.agent.llm import ChatResult, chat
from harness.agent.smoke_cases import CASES, SYSTEM
from harness.config import RUNS_DIR, load_models
from harness.env.tool_schemas import TOOL_SCHEMAS


def signature(result: ChatResult) -> str:
    calls = [[c.name, c.arguments] for c in result.tool_calls]
    return json.dumps({"content": result.content, "calls": calls}, sort_keys=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", default="agent")
    args = parser.parse_args()
    cfg = load_models()[args.role]
    n = min(max(cfg.concurrency, 2), len(CASES))
    prompts = [
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": request}]
        for request, _, _ in CASES[:n]
    ]

    report = []
    all_match = True
    with httpx.Client(timeout=cfg.timeout_s) as client:

        def ask(i: int, temperature: float) -> ChatResult:
            return chat(
                cfg,
                prompts[i],
                TOOL_SCHEMAS,
                seed=i,
                temperature=temperature,
                use_cache=False,
                client=client,
                log_path=None,
            )

        for temperature in dict.fromkeys([cfg.temperature, 0.0]):
            alone = [signature(ask(i, temperature)) for i in range(n)]
            with ThreadPoolExecutor(max_workers=n) as pool:
                replies = pool.map(ask, range(n), [temperature] * n)
                together = [signature(r) for r in replies]
            matches = sum(a == b for a, b in zip(alone, together, strict=True))
            all_match &= matches == n
            print(
                f"temperature {temperature}: {matches}/{n} replies identical alone and in parallel"
            )
            report.append(
                {
                    "temperature": temperature,
                    "prompts": n,
                    "identical": matches,
                    "differing_cases": [i + 1 for i in range(n) if alone[i] != together[i]],
                }
            )

    print("GATE PASSED: parallel rollouts are safe" if all_match else "GATE FAILED: see above")
    RUNS_DIR.mkdir(exist_ok=True)
    out = RUNS_DIR / "determinism.json"
    out.write_text(json.dumps({"model": cfg.model, "results": report}, indent=2))
    print(f"details: {out.relative_to(RUNS_DIR.parent)}")
    return 0 if all_match else 1


if __name__ == "__main__":
    raise SystemExit(main())
