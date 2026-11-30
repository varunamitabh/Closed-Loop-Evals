"""`make check`: is everything Phase 0 needs in place? One line per check, with the fix.

Checks every role in models.yaml, or only the roles named:

    make check                  # agent, judge and large
    make check ROLES=agent      # just the agent server (Phases 0 and 1)
"""

from __future__ import annotations

import argparse
import sys

import httpx

from harness.agent.llm import ModelNotAvailable, local_revision, pinned_revision
from harness.config import LOCAL_PROVIDERS, load_lock, load_models

START_HINT = {
    "vllm": "on the GPU node: source scripts/hpc/vllm_up.sh",
    "ollama": "open the Ollama app, then run this again",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roles", nargs="*", help="roles to check (default: all of them)")
    args = parser.parse_args()

    models = load_models()
    unknown = sorted(set(args.roles) - set(models))
    if unknown:
        print(f"unknown role(s): {unknown}. models.yaml has: {sorted(models)}")
        return 2
    chosen = [c for role, c in models.items() if not args.roles or role in args.roles]

    failures = 0

    def report(state: str, label: str, detail: str = "", fix: str = "") -> None:
        nonlocal failures
        failures += state == "FAIL"
        print(f"[{state:<4}] {label}" + (f": {detail}" if detail else ""))
        if fix:
            print(f"         fix: {fix}")

    version = sys.version_info
    report(
        "OK" if version >= (3, 12) else "FAIL",
        "Python",
        f"{version.major}.{version.minor}.{version.micro}",
    )

    lock = load_lock()
    seen: set[tuple[str, str]] = set()
    with httpx.Client(timeout=15) as client:
        for cfg in chosen:
            if (cfg.base_url, cfg.model) in seen:
                continue  # the judge shares the agent's server and model
            seen.add((cfg.base_url, cfg.model))
            label = f"{cfg.role} ({cfg.model})"

            if cfg.provider in LOCAL_PROVIDERS:
                try:
                    revision = local_revision(cfg, client)
                except ModelNotAvailable as exc:
                    report("FAIL", label, str(exc), START_HINT[cfg.provider])
                    continue
                report("OK", label, f"served at {cfg.base_url}, revision {revision[:12]}")
                pinned = pinned_revision(cfg, lock)
                if pinned == revision:
                    report("OK", f"{cfg.role} pin", "models.lock.json matches")
                elif pinned:
                    report(
                        "FAIL",
                        f"{cfg.role} pin",
                        f"serving {revision[:12]}, pinned {pinned[:12]}",
                        "results would not be comparable; serve the pinned revision",
                    )
                else:
                    report("TODO", f"{cfg.role} pin", "not pinned yet", "`make pin` after smoke")
                continue

            # A hosted OpenAI-compatible endpoint.
            key = cfg.api_key()
            if not key:
                report(
                    "FAIL",
                    label,
                    f"{cfg.api_key_env} is not set",
                    "cp .env.example .env, then put your key in .env",
                )
                continue
            try:
                resp = client.get(
                    f"{cfg.base_url}/models", headers={"Authorization": f"Bearer {key}"}
                )
            except httpx.HTTPError as exc:
                report("FAIL", label, f"{cfg.base_url}: {type(exc).__name__}")
                continue
            if resp.status_code == 401:
                report("FAIL", label, f"{cfg.base_url} rejected the key")
            elif resp.status_code >= 400:
                report("FAIL", label, f"status {resp.status_code}")
            else:
                ids = sorted(m["id"] for m in resp.json().get("data", []))
                if cfg.model in ids:
                    report("OK", label, f"offered by {cfg.base_url}")
                else:
                    report(
                        "FAIL",
                        label,
                        "not offered to this key",
                        "set the model in models.yaml to one of: " + ", ".join(ids[:25]),
                    )

    scope = ", ".join(args.roles) if args.roles else "every role"
    print(f"\nAll checks passed for {scope}." if not failures else f"\n{failures} check(s) failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
