"""`make pin`: record the exact revision of each local model in models.lock.json.

For vLLM this is the Hugging Face commit being served; for Ollama, the model file's digest.
After this, chat() refuses to run if the served model changes, so every number in the
project comes from one known set of weights. Run it on the HPC (D-032). Commit the file.

A role whose server is not running is skipped with a note, and whatever was pinned is still
written. Name roles to pin only those:

    make pin                  # every local role that is being served
    make pin ROLES=agent      # the agent model only
"""

from __future__ import annotations

import argparse
import json
from datetime import date

import httpx

from harness.agent.llm import ModelNotAvailable, local_revision, pinned_revision
from harness.config import LOCAL_PROVIDERS, LOCK_FILE, load_lock, load_models


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roles", nargs="*", help="roles to pin (default: all of them)")
    args = parser.parse_args()

    models = load_models()
    unknown = sorted(set(args.roles) - set(models))
    if unknown:
        print(f"unknown role(s): {unknown}. models.yaml has: {sorted(models)}")
        return 2
    chosen = [c for role, c in models.items() if not args.roles or role in args.roles]

    lock = load_lock()
    before = json.dumps(lock, sort_keys=True)
    skipped = []
    with httpx.Client(timeout=15) as client:
        for cfg in chosen:
            if cfg.provider not in LOCAL_PROVIDERS:
                continue
            try:
                revision = local_revision(cfg, client)
            except ModelNotAvailable:
                # Not an error: Phases 0 and 1 run the agent server alone.
                print(f"{cfg.role} ({cfg.model}): skipped, its server is not running")
                skipped.append(cfg.role)
                continue
            previous = pinned_revision(cfg, lock)
            if previous == revision:
                print(f"{cfg.model}: already pinned at {revision[:12]}")
                continue
            if previous:
                print(
                    f"{cfg.model}: RE-PINNED {previous[:12]} -> {revision[:12]}. "
                    "Earlier results used different weights; record this in DECISIONS.md."
                )
            else:
                print(f"{cfg.model}: pinned at {revision[:12]}")
            lock[cfg.model] = {
                "provider": cfg.provider,
                "revision": revision,
                "pinned_on": date.today().isoformat(),
            }

    if json.dumps(lock, sort_keys=True) != before or not LOCK_FILE.exists():
        LOCK_FILE.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
        print(f"wrote {LOCK_FILE.name}; commit it")
    if skipped:
        print(f"not pinned yet: {', '.join(skipped)}. Re-run `make pin` once they are served.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
