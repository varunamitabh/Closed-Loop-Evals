"""`make check`: is everything Phase 0 needs in place? One line per check, with the fix."""

from __future__ import annotations

import sys

import httpx

from harness.config import OLLAMA_URL_ENV, load_lock, load_models, ollama_url_override


def main() -> int:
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

    models = load_models()
    agent, large = models["agent"], models["large"]

    source = f"from {OLLAMA_URL_ENV}" if ollama_url_override() else "from models.yaml"

    with httpx.Client(timeout=15) as client:
        # 1. The local model server.
        digest = None
        try:
            server = client.get(f"{agent.base_url}/api/version").json().get("version", "?")
            report("OK", "Ollama server", f"version {server} at {agent.base_url} ({source})")
            tags = client.get(f"{agent.base_url}/api/tags").json().get("models", [])
            names = {agent.model, f"{agent.model}:latest"}
            digest = next((m["digest"] for m in tags if m.get("name") in names), None)
            if digest:
                report("OK", "Agent model", f"{agent.model}, digest {digest[:12]}")
            else:
                report("FAIL", "Agent model", f"{agent.model} is not pulled", "make pull")
        except httpx.HTTPError:
            report(
                "FAIL",
                "Ollama server",
                f"not reachable at {agent.base_url} ({source})",
                "start Ollama (the app on a laptop; `source scripts/hpc/ollama_up.sh` on the "
                "HPC), then run this again",
            )

        # 2. The pin.
        pinned = load_lock().get(agent.model, {}).get("digest")
        if digest and pinned == digest:
            report("OK", "Model pin", "models.lock.json matches the pulled model")
        elif digest and pinned:
            report(
                "FAIL",
                "Model pin",
                f"pulled {digest[:12]}, pinned {pinned[:12]}",
                "results would not be comparable; re-pull the pinned model or `make pin`",
            )
        elif digest:
            report("TODO", "Model pin", "not pinned yet", "run `make pin` once `make smoke` passes")

        # 3. The hosted model for the low-volume roles.
        key = large.api_key()
        if not key:
            report(
                "FAIL",
                "Hosted API key",
                f"{large.api_key_env} is not set",
                "cp .env.example .env, then put your key in .env",
            )
        else:
            report("OK", "Hosted API key", f"{large.api_key_env} is set")
            try:
                resp = client.get(
                    f"{large.base_url}/models", headers={"Authorization": f"Bearer {key}"}
                )
                if resp.status_code == 401:
                    report(
                        "FAIL",
                        "Hosted endpoint",
                        f"{large.base_url} rejected the key",
                        "check the key matches the provider under `large:` in models.yaml",
                    )
                elif resp.status_code >= 400:
                    report("FAIL", "Hosted endpoint", f"status {resp.status_code}")
                else:
                    ids = sorted(m["id"] for m in resp.json().get("data", []))
                    if large.model in ids:
                        report("OK", "Hosted model", large.model)
                    else:
                        report(
                            "FAIL",
                            "Hosted model",
                            f"{large.model} is not offered to this key",
                            "set `large.model` in models.yaml to one of: " + ", ".join(ids[:25]),
                        )
            except httpx.HTTPError as exc:
                report("FAIL", "Hosted endpoint", f"{large.base_url}: {type(exc).__name__}")

    print("\nAll checks passed." if not failures else f"\n{failures} check(s) failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
