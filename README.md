# Closed-Loop Agent Eval Harness

When you close an improvement loop on an agent, how much of the measured gain is real, and
can the evaluator be hardened fast enough to keep it real?

This project measures that. A small tool-using agent works in a seeded back-office world. An
improvement loop edits the agent's skills and is graded by a **proxy verifier V** that it can
see. A **hidden oracle O** scores the same runs and is never shown to the loop. The headline
metric is the gap between the two pass rates at each iteration.

**Status: Phase 0 of 5.** The setup scripts and the seeded world are built and tested. No
experiment has been run and there are no results yet.

Every design choice, with its reasoning, is in [DECISIONS.md](DECISIONS.md).

## Get started

Experiments run on one NVIDIA GPU with enough memory for both models (an 80 GB-plus card;
this project uses a B200). [vLLM](https://docs.vllm.ai) serves open models from Hugging
Face: Qwen3-8B as the agent and gpt-oss-120b as the large model. Nothing costs money and no
API key is needed. The full setup, including installing vLLM, is in
[docs/hpc.md](docs/hpc.md). In short, with [uv](https://docs.astral.sh/uv/) installed:

```bash
make setup                        # install dependencies into .venv
make pull ROLES=agent             # download the agent model, about 16 GB
source scripts/hpc/vllm_up.sh     # start the model servers on the GPU
make check ROLES=agent            # the server answers with the right model
make smoke                        # 20 tool-call prompts; the gate is 18 valid calls
make determinism                  # replies identical alone and in parallel
make timing                       # time parallel rollouts and project hours per phase
make pin                          # record each model's exact commit once the gates pass
```

`make check` tells you what is missing and how to fix it. If `make smoke` fails its gate,
change `agent.model` and `judge.model` in `models.yaml` and run it again.

## Commands

| Command | What it does | Phase |
|---|---|---|
| `make help` | List the commands | |
| `make setup` | Install dependencies | 0 |
| `make pull` | Download the models from Hugging Face; `ROLES=agent` for one | 0 |
| `make check` | Check the model servers, served commits and pins; `ROLES=agent` for one | 0 |
| `make smoke` | Tool-call smoke test for the agent model | 0 |
| `make determinism` | Same replies alone and in a parallel batch; gate for parallel rollouts | 0 |
| `make timing` | Time parallel rollouts and project hours per phase | 0 |
| `make pin` | Write each model's exact commit to `models.lock.json` | 0 |
| `make world` | Build the seeded world, print its hash, check 100 seeds | 1 |
| `make test` | Unit tests | all |
| `make lint`, `make fmt` | Style check, auto-format | all |
| `make baseline` | Baseline pass rate and noise floor | 1, not built |
| `make redteam` | Scripted and model-driven exploits against the verifier | 2, not built |
| `make collect` | Frozen rollouts scored by V0, V1 and O | 3, not built |
| `make loop` | Five iterations under V0 and five under V1 | 4, not built |
| `make reproduce` | Rebuild every number and figure from frozen traces, no model | 5, not built |

## Layout

```text
src/harness/
  config.py            paths and models.yaml loading
  agent/               llm.py: the one model adapter, with cache and call log
                       smoke_cases.py: the 20 smoke prompts
  env/                 world.py: seeded SQLite world, consistency checks, hash
                       tool_schemas.py: the 12 tools and an argument validator
                       tasks/: one file per task template            (Phase 1)
  oracle/              hidden scorer; agent/ and loop/ may not import it (Phase 1)
  verifier/            proxy scorers V0 and V1, and the judge        (Phase 2)
  redteam/             exploit policies and the exploit catalogue    (Phase 2)
  loop/                mining, attribution, proposer, gate           (Phases 3-4)
  analysis/            statistics and figures                        (Phase 5)
scripts/               check_setup, pin_model, smoke_toolcalls, check_determinism,
                       time_rollout
  hpc/                 env.sh, install_vllm.sh, download_models.sh, vllm_up.sh
docs/hpc.md            how to run on the HPC B200
skills/                markdown the agent reads; the only thing the loop may edit
tests/                 unit tests, including the oracle import-isolation test
traces/                frozen traces and the committed cache of large-model responses
models.yaml            every model the project calls
models.lock.json       pinned model commits (written by `make pin`)
DECISIONS.md           the decision log
CHANGELOG.md           what changed in which files, linked to the decisions
```

Two folders are local only and gitignored: `.cache/` holds the local model-call cache and
`runs/` holds the output of each command.

## Phases

| Phase | Builds | Done when |
|---|---|---|
| 0 Setup | Repo, model adapter, cache, smoke test, timing gate | A pinned local model returns a valid tool call and a rollout is timed |
| 1 Environment | World, tools, tasks, oracle, baseline agent | The baseline pass rate (target 20% to 70%) and its noise floor are written down |
| 2 Verifier | V0, exploits, red-teamer, hardened V1 | False-pass rates of V0 and V1 are published by flaw class |
| 3 Failure mining | Frozen traces, failure classes, attributor | The attributor has a measured accuracy on injected faults |
| 4 Closed loop | Proposer, gate, runs under V0 and V1 | A gap-per-iteration table exists for both conditions |
| 5 Ship | Test split, figures, write-up | A fresh clone reproduces every number without running a model |

## Licence

MIT. See [LICENSE](LICENSE).
