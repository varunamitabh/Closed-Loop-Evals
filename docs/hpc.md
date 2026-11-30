# Running on the HPC B200

All experiments run on the HPC node with the NVIDIA B200 (D-030). The Ollama server and the
harness run on the same node, so every model call stays on that machine. The laptop is for
editing code and running unit tests.

Commands below run from the repo root on the HPC unless the step says otherwise.

## One-time setup

**1. Install uv and the Python dependencies.** Do this on a node with internet access,
usually the login node.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
make setup
```

**2. Install Ollama into your home folder.** No admin rights are needed. If `zstd` is
missing, try `module load zstd` first.

```bash
bash scripts/hpc/install_ollama.sh
echo 'export PATH="$HOME/.local/ollama/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

**3. Choose where model files live.** The default is `~/.ollama/models`. If your home quota
is small, point it at scratch or project space and add the line to `~/.bashrc`:

```bash
export OLLAMA_MODELS=/path/to/scratch/ollama-models
```

**4. Download the agent model.** This needs internet, so do it on the login node. The model
files land in `OLLAMA_MODELS`, which the GPU node reads from the shared filesystem.

```bash
source scripts/hpc/ollama_up.sh    # warns that no GPU is visible; fine for a download
make pull
kill "$HARNESS_OLLAMA_PID"
```

**5. API key, only for the large-model role (D-015).** Smoke and timing do not need it.

```bash
cp .env.example .env    # then put the key in .env on the HPC; never in a chat or commit
```

## Every session on the GPU node

Get onto the GPU node first (an interactive job, or `ssh` to it, as your HPC requires). Use
`tmux` or a batch job for anything long, so a dropped connection does not kill the run.

```bash
cd ~/closed-loop-evals
source scripts/hpc/ollama_up.sh
```

It prints the server address and the GPU Ollama found. It should say `library=CUDA` and
`NVIDIA B200`. If it does not, the model will run on the CPU; stop and read the log it names.

Then the Phase 0 sequence:

```bash
make check     # Ollama server, model and digest; the API key line can fail for now
make smoke     # 20 tool-call prompts; the gate is 18 valid
make timing    # seconds per rollout on the B200, and projected hours per phase
make pin       # only after smoke passes (D-032)
```

Stop the server when you are done:

```bash
kill "$HARNESS_OLLAMA_PID"
```

## What to send back

So the laptop copy and the decision log stay current, copy these back after each run:

- the output of `make check`, especially the model digest (compare with `7f3251fa6878`, the
  laptop's digest; see D-032)
- the pass count from `make smoke`
- `runs/timing.json`
- `models.lock.json`, once `make pin` has run

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `ollama: command not found` | PATH not set | Step 2, then open a new shell |
| `make pull` hangs or fails on the GPU node | No outbound internet there | Pull on the login node (step 4) |
| GPU line says CPU, or none appears | Started on a node without the GPU, or `CUDA_VISIBLE_DEVICES` is empty | Start it on the GPU node |
| `make check` says "not reachable" | Server not started in this shell | `source scripts/hpc/ollama_up.sh` in the same shell |
| `PinMismatch` | The pulled model changed after `make pin` | Re-pull the pinned model; re-pin only with a new decision entry |

## Where this differs from the laptop

- `HARNESS_OLLAMA_URL` replaces the address in `models.yaml` (D-031). `ollama_up.sh` sets
  it, and also sets `OLLAMA_HOST` so the `ollama` command talks to the same server.
- The server listens on 127.0.0.1, so it cannot be reached from other machines.
- `OLLAMA_NUM_PARALLEL` is 1, because the harness sends one request at a time. Raising it
  needs a decision entry (see D-030).
