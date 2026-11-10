"""`make pin`: record the digest of each local model in models.lock.json.

After this, chat() refuses to run if the pulled model file changes, so every number in the
project comes from one known set of weights. Commit models.lock.json.
"""

from __future__ import annotations

import json
from datetime import date

import httpx

from harness.agent.llm import ollama_digest
from harness.config import LOCK_FILE, load_lock, load_models


def main() -> int:
    lock = load_lock()
    with httpx.Client(timeout=15) as client:
        for cfg in load_models().values():
            if cfg.provider != "ollama":
                continue
            digest = ollama_digest(cfg, client)
            previous = lock.get(cfg.model, {}).get("digest")
            if previous == digest:
                print(f"{cfg.model}: already pinned at {digest[:12]}")
                continue
            if previous:
                print(
                    f"{cfg.model}: RE-PINNED {previous[:12]} -> {digest[:12]}. "
                    "Earlier results used different weights; record this in DECISIONS.md."
                )
            else:
                print(f"{cfg.model}: pinned at {digest[:12]}")
            lock[cfg.model] = {"digest": digest, "pinned_on": date.today().isoformat()}
    LOCK_FILE.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
