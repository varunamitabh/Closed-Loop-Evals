"""`make pin`: record the exact revision of each local model in models.lock.json.

For vLLM this is the Hugging Face commit being served; for Ollama, the model file's digest.
After this, chat() refuses to run if the served model changes, so every number in the
project comes from one known set of weights. Run it on the HPC (D-032). Commit the file.
"""

from __future__ import annotations

import json
from datetime import date

import httpx

from harness.agent.llm import local_revision, pinned_revision
from harness.config import LOCAL_PROVIDERS, LOCK_FILE, load_lock, load_models


def main() -> int:
    lock = load_lock()
    with httpx.Client(timeout=15) as client:
        for cfg in load_models().values():
            if cfg.provider not in LOCAL_PROVIDERS:
                continue
            revision = local_revision(cfg, client)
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
    LOCK_FILE.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
