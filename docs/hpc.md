# Running on a GPU node

The experiments run on a single NVIDIA GPU (this project uses a B200). vLLM serves the
models: Qwen3-8B as the agent and judge, and gpt-oss-120b as the large model. All of it is
free. vLLM and both models are open source under Apache 2.0, and Hugging Face downloads need
no account or key.

These steps assume a shared cluster, where the home folder is small and there is a separate
folder with plenty of room. The scripts call that folder `BIG`. Model weights, vLLM, uv,
Python and every cache go there; the repo can live anywhere.

Ask the job for enough **host** memory as well as the GPU. vLLM reads the weights through
CPU memory before they reach the card, so a job with only a few GB dies part way through
loading. What it needs is its own working set, roughly 6 to 8 GB, plus room for one
checkpoint shard at a time and the page cache it prefetches into. Request **64 GB** for the
agent model, which is measured to be comfortable. From Phase 2, ask for **96 GB** and take
more if the queue gives it; the large model's real figure is measured the first time it
loads. Extra CPU cores do not help: they speed the prefetch threads a little and nothing
else.

| What | Where |
|---|---|
| The repo, its `.venv/`, `runs/` and `.cache/llm/` | wherever you clone it |
| Model weights, vLLM, uv, Python and every download cache | `$BIG`, about 100 GB |

## One-time setup (on a node with internet access)

**1. Tell the scripts where `BIG` is.** `scripts/hpc/site.env` is ignored by git, so your
paths never reach the repo. That also means it does not arrive with a clone: every fresh
checkout needs it once, or `env.sh` configures nothing and `uv` and vLLM both go missing.

```bash
echo 'BIG=/your/large/storage' > scripts/hpc/site.env
```

`scripts/hpc/site.env.example` is the same thing with a comment, if you would rather copy and
edit. The file lives beside the repo, so it survives moving between nodes.

**2. Load the environment in every new shell.** Add one line to `~/.bashrc`, using your
repo's location:

```bash
echo 'source /path/to/repo/scripts/hpc/env.sh' >> ~/.bashrc
source ~/.bashrc
echo "$HF_HOME"    # should print your BIG folder followed by /hf
```

If `BIG` is unset or points at a folder that doesn't exist, `env.sh` says so and configures
nothing.

**3. Install uv, then the project's dependencies.**

```bash
curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
make setup
```

**4. Install vLLM** into its own environment (`$BIG/vllm-env`, about 10 GB).

```bash
bash scripts/hpc/install_vllm.sh
```

The last line it prints should name vLLM 0.34.0 and a CUDA build of PyTorch.

**5. Download the models** into `$BIG/hf`. Phases 0 and 1 need only the agent model, about
16 GB:

```bash
make pull ROLES=agent
```

The large model (about 65 GB) is first used in Phase 2. Fetch it then, or run `make pull`
with no `ROLES` to download both at once.

## Every session on the GPU node

Get onto the GPU node however your cluster requires and start `tmux`, so a dropped
connection doesn't kill a run. On Slurm, asking for one GPU and 64 GB of host memory looks
like this:

```bash
srun -p <gpu-partition> --gres=gpu:1 -c 6 --mem=64gb -t 10:00:00 --pty bash -i
```

Then, from the repo root:

```bash
source scripts/hpc/vllm_up.sh agent     # Phases 0 and 1 need only the agent
```

From Phase 2 on, run `source scripts/hpc/vllm_up.sh` with no argument to start the large
model too. The first start takes several minutes per model. When a server is ready, the
script prints its address and the GPU memory in use.

Then the Phase 0 checks:

```bash
make check ROLES=agent   # the server answers and serves the pinned model
make smoke               # 30 tool-call prompts; passes at 27 valid
make determinism         # identical replies alone and in parallel
make timing              # rollouts 16 at a time; projected time per phase
make pin                 # record the model's commit, once smoke and determinism pass
```

Drop `ROLES=agent` once the large model is running too, because plain `make check` reports
any role whose server is down as a failure. `make pin` records whichever models are being
served, so run it again after starting the large one.

Stop the servers when you're done:

```bash
vllm_down
```

Every command writes its output to `runs/`, which git ignores. Results worth keeping are
copied into [`results/`](../results/README.md).

## If something fails

| Symptom | Likely cause | Fix |
|---|---|---|
| `env.sh: BIG is not set` | `scripts/hpc/site.env` is missing | Step 1 |
| `No space left on device` | Something still writes to the home folder | Check that `env.sh` ran: `echo $HF_HOME` |
| `uv: command not found` | PATH not loaded | `source ~/.bashrc` |
| `make pull` hangs on the GPU node | No outbound internet there | Run it on a login node |
| `vllm_up.sh` says the model is not downloaded | The pull didn't finish, or a different commit is pinned | `make pull` on a login node |
| `Engine core initialization failed`, right after `Loading safetensors checkpoint shards: 0/5` | The job's host memory is smaller than the checkpoint, so the loader was killed | Restart the job with `--mem=64gb` or more |
| vLLM runs out of memory at start-up | The two servers' memory shares are too big together | Lower `HARNESS_LARGE_GPU_FRACTION` (default 0.55) |
| `make determinism` fails | Batch-invariant mode isn't holding on this setup | Set `concurrency: 1` for the agent in `models.yaml` |
| `PinMismatch` | The server is serving a different commit from the pinned one | Serve the pinned commit; only re-pin on purpose |

## How it fits together

- `vllm_up.sh` picks free ports and exports `HARNESS_AGENT_URL` and `HARNESS_LARGE_URL`,
  which `models.yaml` reads. The servers listen on 127.0.0.1 only.
- Each model is served from its downloaded snapshot folder, which is named after its
  Hugging Face commit. The harness reads that commit back from the server and checks it
  against `models.lock.json`.
- The agent server runs with `VLLM_BATCH_INVARIANT=1`, so a reply doesn't depend on what else
  is in the batch. It takes 30% of GPU memory and the large server takes 55%.
- vLLM's start-up log reports the whole node's RAM, not the share your job was granted, so
  its `Available RAM` line is not a check that the job is big enough.
