# Results

Measured results, newest phase first. Each phase keeps its raw output next to this page, so
any number here can be checked against the file it came from.

| Phase | Status | Results |
|---|---|---|
| 0 Setup | Done, 30 Nov 2026 | [below](#phase-0-can-one-gpu-carry-the-experiment) and [`phase0/`](phase0/) |
| 1 Environment | In progress | none yet |
| 2 to 5 | Planned | none yet |

There are no loop results yet. Phase 0 only answers whether the setup can carry the
experiment. The first experimental number is the baseline pass rate from Phase 1.

## Phase 0: can one GPU carry the experiment?

Run on 30 Nov 2026. Before building the experiment I needed to know three things: that the
agent model produces valid tool calls, that running rollouts in parallel doesn't change what
it says, and that the whole study fits in a reasonable amount of GPU time. All three checks
passed.

### Setup

| | |
|---|---|
| GPU | one NVIDIA B200, 183 GB |
| Server | vLLM 0.34.0, batch-invariant mode on |
| Agent model | `Qwen/Qwen3-8B`, bf16, thinking off |
| Pinned commit | `b968826d9c46dd6066d109eabc6255188de91218` ([`models.lock.json`](../models.lock.json)) |
| Sampling | temperature 0.7, top_p 0.8, top_k 20, a fixed seed per call |
| Memory | 30% of the GPU: 15.3 GiB of weights, 36.5 GiB of KV cache |

The server took 8½ minutes from launch to ready on its first start: about 3 minutes of
Python start-up, 81 seconds loading weights, 65 seconds compiling, and the rest warming up.

### The three gates

| Gate | Passes if | Result |
|---|---|---|
| Tool calls (`make smoke`) | at least 18 of 20 calls are valid | **20 of 20** valid, right tool and right arguments |
| Determinism (`make determinism`) | every reply is identical alone and in a batch | **16 of 16** identical, at temperature 0.7 and at 0 |
| Time (`make timing`) | Phase 4 projects under 40 hours | Phase 4 projects at **13 to 25 minutes** |

#### Tool calls

The smoke test sends 20 one-line requests, each needing one of the environment's tools. It
ran against the 12 tools the world had at the time; the incident layer took that to 20
(D-057), and the gate has not been rerun since:
refund a double charge, merge two duplicate tickets, and so on. Every call came back
schema-valid, with the right tool and the right arguments. The median reply took 0.65
seconds. The first took 6.3 seconds while the server warmed up.

#### Determinism

Parallel rollouts are only worth having if they give the same text as running one at a time.
That isn't guaranteed. Batching requests on a GPU changes the order of floating-point sums,
which can flip a sampled token, so a rollout's text could depend on whatever else happened to
be running. vLLM has a mode that prevents this, but a closed bug report said it failed on B200
hardware, so I didn't want to take it on trust. The check sends 16 prompts one at a time,
then all at once with the same seeds, and compares the replies character by character. All
16 matched at both temperatures. The server log confirms the mode was on: vLLM fell back to
FlashAttention 2 because version 4 doesn't support it.

#### Time

32 scripted rollouts of 10 calls each, run 16 at a time, finished in 13.5 seconds of wall
clock. One after another they would have taken 187 seconds, so the parallel run was about 14
times faster.

| Stage | Rollouts | Projected time |
|---|---|---|
| Phases 1 and 3: calibration, collection, fault injection | 300 | 2 minutes |
| Phase 4: the loop, 5 iterations under 2 verifiers | 1,900 to 3,500 | 13 to 25 minutes |
| Phase 5: test split | 180 | 1 minute |

For comparison, a smaller Qwen model (`qwen3.5:4b`) on the 8 GB laptop this project started
on took six minutes to write a one-sentence reply.

### What these numbers do not show

- Whether the agent is any good. The smoke test checks single tool calls, and says nothing
  about finishing a task. A perfect score is a little worrying, in fact: the study needs the
  agent to fail 20% to 70% of the time, and if the Phase 1 baseline comes in above that, the
  tasks are too easy for this model.
- How fast real rollouts will be. The timed ones are scripted. Every tool returns the same
  canned result, and the agent called a tool in only 79 of 320 steps; the rest of the time it
  replied in a few words and was told to continue. Real tasks bring more tool calls, longer
  replies and more varied prompts, which also defeats some of vLLM's prompt caching, so
  expect real rollouts to be several times slower. Even at ten times slower, Phase 4 fits in
  about four hours.
- Anything about the large model. gpt-oss-120b, which proposes skill edits from Phase 2 on,
  wasn't started for these runs.

### Raw files

| File | What it is |
|---|---|
| [`phase0/smoke.json`](phase0/smoke.json) | every smoke request, the call the model made, and its latency |
| [`phase0/determinism.json`](phase0/determinism.json) | matches per temperature, and which prompts differed (none) |
| [`phase0/timing.json`](phase0/timing.json) | every step of every timed rollout: latency, tokens, tool calls |
| [`phase0/llm_calls.jsonl`](phase0/llm_calls.jsonl) | one line per model call (341), with tokens, latency and model commit, no message text |
| [`phase0/vllm_agent_server.log`](phase0/vllm_agent_server.log) | the vLLM server's start-up log |

The host name and storage paths in `timing.json` and the server log were replaced with
`b200-node` and `$BIG`. Nothing else was edited. The determinism check does not write to the
call log, so its 64 calls are not in `llm_calls.jsonl`.

### Reproduce

On a GPU node with vLLM installed ([setup](../docs/hpc.md)):

```bash
source scripts/hpc/vllm_up.sh agent
make check ROLES=agent && make smoke && make determinism && make timing
```

The served model must match the pinned commit, or the harness refuses to run.
