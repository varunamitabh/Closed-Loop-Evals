# Running on the HPC B200

All experiments run on the HPC node with the NVIDIA B200 (D-030). vLLM serves the models on
that GPU (D-033): Qwen3-8B as the agent and judge (D-034), and gpt-oss-120b as the large
model (D-035). Everything here is free: vLLM and both models are open source under Apache
2.0, and Hugging Face downloads need no account or key.

Two places on the HPC:

| What | Where |
|---|---|
| The repo, its `.venv/`, `runs/` and `.cache/llm/` | `/blue/iruchkin/amitabh.varun/multimodal_wm/Closed-Loop-Evals` |
| Model weights, vLLM, uv, Python and every download cache | `/orange/iruchkin/amitabh.varun` |

The home folder is full, so nothing large goes there.

## One-time setup (login node, which has internet)

**1. Load the environment from the repo.**

```bash
cd /blue/iruchkin/amitabh.varun/multimodal_wm/Closed-Loop-Evals
echo 'source /blue/iruchkin/amitabh.varun/multimodal_wm/Closed-Loop-Evals/scripts/hpc/env.sh' >> ~/.bashrc
source ~/.bashrc
echo "$HF_HOME"    # should print /orange/iruchkin/amitabh.varun/hf
```

`scripts/hpc/env.sh` points uv, Python, Hugging Face, vLLM and every cache at
`/orange/iruchkin/amitabh.varun`. To use another folder for those, set `BIG` before
sourcing it.

**2. Install uv, then the project's dependencies.**

```bash
curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
make setup
```

**3. Install vLLM** into its own environment (`$BIG/vllm-env`, about 10 GB).

```bash
bash scripts/hpc/install_vllm.sh
```

The last line it prints should name vLLM 0.34.0 and a CUDA build of PyTorch.

**4. Download the models** into `$BIG/hf`. Phases 0 and 1 need only the agent model, about
16 GB:

```bash
make pull ROLES=agent
```

The large model (about 65 GB) is first used in Phase 2. Fetch it when you get there, or run
`make pull` with no `ROLES` to download both at once.

No API key is needed for anything above.

## Every session on the GPU node

Get onto the GPU node (an interactive job, or `ssh`, as your HPC requires) and start `tmux`,
so a dropped connection does not kill a run. Then:

```bash
cd /blue/iruchkin/amitabh.varun/multimodal_wm/Closed-Loop-Evals
source scripts/hpc/vllm_up.sh agent     # Phase 0 and 1 need only the agent
```

Use `source scripts/hpc/vllm_up.sh` (no argument) from Phase 2 on, to start the large model
too. Loading takes a few minutes per model. When it is ready it prints the server addresses
and the GPU memory in use.

Then the Phase 0 sequence:

```bash
make check ROLES=agent   # the server answers and serves the right model
make smoke               # 20 tool-call prompts; the gate is 18 valid
make determinism         # replies identical alone and in parallel; gate for parallel rollouts
make timing              # rollouts 16 at a time; projected hours per phase
make pin                 # only after smoke and determinism pass (D-032, D-037)
```

Drop `ROLES=agent` once the large model is running too, from Phase 2 on; plain `make check`
reports a role whose server is not up as a failure. `make pin` records whichever models are
being served, so re-run it after starting the large one.

Stop the servers when you are done:

```bash
vllm_down
```

## What to send back

Copy these back to the laptop after each run, so the repo and the decision log stay current:

- the output of `make check`, `make smoke` and `make determinism`
- `runs/timing.json` and `runs/determinism.json`
- `models.lock.json`, once `make pin` has run (commit it)

## If something fails

| Symptom | Likely cause | Fix |
|---|---|---|
| `No space left on device` | Something still writes to home | Check `source scripts/hpc/env.sh` ran (`echo $HF_HOME`) |
| `uv: command not found` | PATH not loaded | `source ~/.bashrc` |
| `make pull` hangs on the GPU node | No outbound internet there | Run it on the login node |
| `vllm_up.sh` says the model is not downloaded | Pull did not finish, or a different revision is pinned | `make pull` on the login node |
| vLLM exits during startup with an out-of-memory error | The two servers' memory shares are too large together | Lower `HARNESS_LARGE_GPU_FRACTION` (default 0.55) |
| `make determinism` fails | Batch-invariant mode is not holding on this setup | Set `concurrency: 1` for the agent in `models.yaml` and add a decision entry (D-036) |
| `PinMismatch` | The served commit is not the pinned one | Serve the pinned commit; re-pin only with a new decision entry |

## How it fits together

- `vllm_up.sh` picks free ports and exports `HARNESS_AGENT_URL` and `HARNESS_LARGE_URL`;
  `models.yaml` reads them (D-038). Servers listen on 127.0.0.1 only.
- Each model is served from its downloaded snapshot folder, which is named by its Hugging Face
  commit. The harness reads that commit back from the server to pin the weights (D-037).
- The agent server runs with `VLLM_BATCH_INVARIANT=1`, so a reply does not depend on what
  else is in the batch (D-036). It takes 30% of GPU memory; the large server takes 55%.
