# Change log

What changed in the repo, file by file, and which decision in [DECISIONS.md](DECISIONS.md)
explains it. Newest first.

## 2026-11-30 Run experiments on the HPC B200

Decisions: D-030 (new), D-031 (new), D-032 (new); D-013 and D-017 marked superseded.

| File | Change |
|---|---|
| `src/harness/config.py` | New `OLLAMA_URL_ENV` and `ollama_url_override()`. `load_models()` replaces `base_url` for Ollama roles when `HARNESS_OLLAMA_URL` is set (D-031). |
| `src/harness/agent/llm.py` | The "not reachable" error now also says how to start Ollama on the HPC. Message text only. |
| `scripts/check_setup.py` | Prints whether the Ollama address came from `models.yaml` or `HARNESS_OLLAMA_URL`; the fix hint mentions the HPC script. |
| `scripts/time_rollout.py` | Says "this machine" instead of "the laptop"; the over-budget verdict no longer points to Kaggle. `runs/timing.json` gains `host` and `ollama_url` (D-030). |
| `scripts/hpc/install_ollama.sh` | New. Installs Ollama 0.40.16 into `~/.local/ollama` without admin rights. |
| `scripts/hpc/ollama_up.sh` | New. Sourced on the GPU node: starts `ollama serve` on a free port, waits for it, exports `HARNESS_OLLAMA_URL` and `OLLAMA_HOST`, and prints the GPU it found. |
| `tests/test_config.py` | New. Three tests for the address override. |
| `.env.example` | Adds an empty `HARNESS_OLLAMA_URL=` line with a comment. |
| `docs/hpc.md` | New. Setup and per-session steps on the HPC. |
| `README.md` | "Get started" points to `docs/hpc.md`; the layout lists `scripts/hpc/`, `docs/` and this file. |
| `DECISIONS.md` | Adds D-030, D-031 and D-032 and their index rows. Sets the status of D-013 and D-017, and their index rows, to "Superseded by D-030". No other old text changed. |
| `CHANGELOG.md` | New. This file. |

Not changed: `models.yaml`, `Makefile`, the model, the sampling settings and the cache key.

Checked on the laptop: 31 unit tests pass, `ruff check` and `ruff format --check` are clean,
and `ollama_up.sh` started a server, exported the address and was picked up by the harness.
Not yet run on the HPC.
