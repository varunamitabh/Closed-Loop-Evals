# Change log

What changed in the repo, file by file, and which decision in [DECISIONS.md](DECISIONS.md)
explains it. Newest first.

## 2026-11-30 Phase 0 passed on the B200; fix `make pin` and the hour display

Every Phase 0 gate passed. Two things to fix, both found by running it:

- `make pin` wrote nothing. It pinned the agent in memory, then stopped on the large model's
  server being down before saving, so `models.lock.json` was never created.
- `make timing` printed `0 h` for every phase, because the projections are now minutes.

Decisions: D-036 moves from Provisional to Accepted; measurements recorded in the Outcome
lines of D-030, D-032, D-034, D-036 and D-037. D-034 stays Provisional, because smoke
measures single tool calls, not task success.

| File | Change |
|---|---|
| `scripts/pin_model.py` | Skips a role whose server is not running, with a note, instead of raising, and still writes whatever was pinned. Takes role names like `check` and `pull`. Says when it wrote the file and which roles are still unpinned. |
| `Makefile` | `pin` passes `$(ROLES)`. |
| `scripts/time_rollout.py` | New `clock()`: minutes under an hour, one decimal under 10 hours. |
| `DECISIONS.md` | D-036 Accepted in the index and its entry; Outcome lines on D-030, D-032, D-034, D-036, D-037. No other old text changed. |
| `CHANGELOG.md` | This entry. |

Measured on one B200, from `runs/`:

| Gate | Result |
|---|---|
| `make smoke` | 20/20 schema-valid, 20/20 right tool, 20/20 right arguments (gate was 18/20) |
| `make determinism` | 16/16 replies identical alone and in parallel, at temperature 0.7 and 0 |
| `make timing` | 32 rollouts 16 at a time in 14 s; 0.44 s of wall clock per rollout, median 0.66 s per call |
| Projection | about 2 min for Phases 1 and 3, 14 to 26 min for Phase 4, 1 min for Phase 5, against a 40-hour gate |

## 2026-11-30 Check one role; stop vLLM warning about VLLM_ENV

First run on the B200. The agent server came up and served the pinned commit, but
`make check` failed on the large model, which Phases 0 and 1 do not start. The vLLM log also
warned `Unknown vLLM environment variable detected: VLLM_ENV`, because vLLM reads every
`VLLM_*` variable as one of its own. No decision entry: both are usability fixes.

| File | Change |
|---|---|
| `scripts/check_setup.py` | Takes role names and checks only those; no names still means all. An unknown role exits 2 and lists the valid ones. The closing line names what was checked. |
| `Makefile` | `check` passes `$(ROLES)`, so `make check ROLES=agent` works. |
| `scripts/hpc/env.sh` | `VLLM_ENV` renamed to `HARNESS_VLLM_ENV`, with a comment saying why. |
| `scripts/hpc/install_vllm.sh`, `download_models.sh`, `vllm_up.sh` | Use the new name. Anyone who sourced the old `env.sh` must re-source it. |
| `docs/hpc.md`, `README.md` | The Phase 0 sequence uses `make check ROLES=agent`, and says when to drop it. |
| `CHANGELOG.md` | This entry. |

Measured on the B200 (log `runs/vllm_agent_c0906a-s15.ufhpc_8000.log`): Qwen3-8B at commit
`b968826d9c46` loaded in about 4 minutes, 15.3 GiB of weights with 36.5 GiB of KV cache
inside the 30% memory share, and 30x concurrency available for 8,192-token requests.
Batch-invariant mode is active: vLLM chose FlashAttention 2 because version 4 does not
support it. FlashInfer kernels are unavailable (no `nvcc` or `ninja` in the environment), so
sampling uses the fallback path; that costs some speed and is not a correctness problem.

## 2026-11-30 Download one model instead of all of them

`make pull` fetched both models, about 80 GB, when Phases 0 and 1 need only the agent's
16 GB. No decision entry: which models the project uses is unchanged (D-034, D-035).

| File | Change |
|---|---|
| `scripts/hpc/download_models.sh` | Takes role names as arguments and downloads only those models; no arguments still means all. An unknown role is an error that lists the valid ones. |
| `Makefile` | `pull` passes `$(ROLES)`, so `make pull ROLES=agent` works. |
| `docs/hpc.md`, `README.md` | Step 4 and the quick start download the agent model first and say when the large one is needed. |
| `CHANGELOG.md` | This entry. |

## 2026-11-30 env.sh warns when BIG points nowhere

A stale `export BIG=` line in `~/.bashrc` silently overrode the folder in `env.sh`, because
`BIG` is only filled in when unset, and the wrong path failed quietly. No decision entry.

| File | Change |
|---|---|
| `scripts/hpc/env.sh` | Warns on stderr if `$BIG` is not an existing directory, and says that a stale `export BIG=` in `~/.bashrc` is one cause. |
| `CHANGELOG.md` | This entry. |

## 2026-11-30 Correct the /orange path

The downloads folder is `/orange/iruchkin/amitabh.varun`, not `/orange/amitabh.varun` as the
two entries below say. Found when `$HF_HOME` printed the wrong path on the HPC. No decision
entry: a path correction.

| File | Change |
|---|---|
| `scripts/hpc/env.sh` | `BIG` defaults to `/orange/iruchkin/amitabh.varun`. |
| `docs/hpc.md` | The same path in the table and in step 1; steps 3 and 4 now say `$BIG` instead of repeating it. |
| `CHANGELOG.md` | This entry. |

## 2026-11-30 Repo on /blue, models on /orange

On the HPC the repo lives at `/blue/iruchkin/amitabh.varun/multimodal_wm/Closed-Loop-Evals`,
and only the downloads go to `/orange/amitabh.varun`. No decision entry: this changes paths
in the instructions only. No code changed: the scripts find the repo from their own location,
and `env.sh` already sent every download and cache to `/orange`.

| File | Change |
|---|---|
| `scripts/hpc/env.sh` | The `~/.bashrc` line in the header comment points at the repo on `/blue`. |
| `docs/hpc.md` | A table of what lives where; step 1 no longer clones onto `/orange`; the GPU-node `cd` uses the `/blue` path. |
| `CHANGELOG.md` | This entry. |

## 2026-11-30 vLLM on the B200, Qwen3-8B, gpt-oss-120b locally, parallel rollouts

Varun chose: vLLM (because it is free), Qwen3-8B as the agent, the large model on the B200,
and parallel rollouts with batch-invariant mode. Install location: `/orange/amitabh.varun`.
Decisions: D-033 to D-038 (new); D-014, D-015, D-023 and D-031 marked superseded; D-030's
status notes that its Ollama details are superseded.

| File | Change |
|---|---|
| `models.yaml` | All roles `provider: vllm`. Agent and judge `Qwen/Qwen3-8B`, thinking off, agent top_p 0.8 and top_k 20, `concurrency: 16`. Large `openai/gpt-oss-120b`, cache `traces/large_cache`. Addresses are `${HARNESS_AGENT_URL:-...}` and `${HARNESS_LARGE_URL:-...}`. Groq kept as a commented-out fallback. (D-034, D-035, D-036, D-038) |
| `src/harness/config.py` | New provider `vllm`; new fields `extra_body` and `concurrency`; `${NAME:-default}` substitution in `base_url`. Removes `HARNESS_OLLAMA_URL` and `ollama_url_override()`. (D-033, D-038) |
| `src/harness/agent/llm.py` | `vllm` uses the OpenAI-compatible path with no key; `extra_body` is sent and is part of the cache key; the revision is the Hugging Face commit read from the server (`vllm_revision`, `local_revision`, `pinned_revision`); the call log is written under a lock for parallel threads. The Ollama error text goes back to its original wording. (D-033, D-036, D-037) |
| `scripts/check_setup.py` | Rewritten to check each role's server: vLLM or Ollama by revision and pin, or a hosted endpoint by key. |
| `scripts/pin_model.py` | Pins vLLM models by commit, as `revision` entries. (D-037) |
| `scripts/time_rollout.py` | Runs rollouts `concurrency` at a time after one untimed warm-up call; projects wall-clock hours; `timing.json` adds `rollouts`, `concurrency`, `wall_clock_s`, `rollout_latency_s`, and renames the per-step list to `steps`. (D-036) |
| `scripts/check_determinism.py` | New. `make determinism`: replies must be identical alone and in parallel, at the agent's temperature and at 0. (D-036) |
| `scripts/hpc/env.sh` | New. Points uv, Python, Hugging Face, vLLM and all caches at `/orange/amitabh.varun`. |
| `scripts/hpc/install_vllm.sh` | New. Installs vLLM 0.34.0 into its own environment. (D-033) |
| `scripts/hpc/download_models.sh` | New. `make pull`: downloads each vLLM model, at its pinned commit if there is one. (D-037) |
| `scripts/hpc/vllm_up.sh` | New, sourced. Starts the agent server (batch-invariant, 30% of GPU memory) and optionally the large server (55%) on free ports; exports the addresses; `vllm_down` stops them. (D-033, D-035, D-036, D-038) |
| `scripts/hpc/install_ollama.sh`, `scripts/hpc/ollama_up.sh` | Removed. (D-033) |
| `traces/hosted_cache/` | Renamed to `traces/large_cache/`. (D-035) |
| `Makefile` | `pull` runs `download_models.sh`; new `determinism` target; help texts updated. |
| `.env.example` | Keys are now optional fallbacks; adds `HARNESS_AGENT_URL` and `HARNESS_LARGE_URL`; removes `HARNESS_OLLAMA_URL`. |
| `tests/test_config.py` | Rewritten for `${...}` addresses and the new fields (6 tests). |
| `tests/test_llm.py` | 5 new tests for the vLLM path: no key, extra fields, commit revision, pin mismatch, wrong model served. |
| `docs/hpc.md` | Rewritten for vLLM under `/orange/amitabh.varun`. |
| `README.md` | "Get started", the command table and the layout describe vLLM. |
| `DECISIONS.md` | Adds D-033 to D-038 and their index rows; marks D-014, D-015, D-023 and D-031 superseded and notes it on D-030. No other old text changed. |

Checked on the laptop: 39 unit tests pass and lint is clean. `make check`, `make pin`,
`make determinism` and `make timing` ran end to end against a stand-in server that mimics
vLLM's API. `vllm_up.sh` needs a CUDA GPU, so it has only been syntax-checked. Nothing has
run on the B200 yet.

## 2026-11-30 HPC home folder is full

`install_ollama.sh` failed on the HPC with "No space left on device" in the home folder.
No decision entry: this changes where files are stored, not what the experiment does.

| File | Change |
|---|---|
| `docs/hpc.md` | New step 0: set `OLLAMA_PREFIX`, `OLLAMA_MODELS`, `UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR` and `UV_INSTALL_DIR` to a large-quota folder, and keep the repo there too. New troubleshooting row for the error. |
| `CHANGELOG.md` | This entry. |

No code changed: `install_ollama.sh` already read `OLLAMA_PREFIX`, and `ollama_up.sh`
already read `OLLAMA_MODELS`.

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
