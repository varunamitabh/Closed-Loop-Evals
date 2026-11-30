# Decision log

Every design decision in this project, with its reasoning. It exists so that each choice can
be explained and defended later, and so that a reader can see how evidence changed the plan.

## How to use this file

- Add an entry **before** the change it describes is merged.
- Never rewrite an old entry. When a decision changes, add a new entry and mark the old one
  `Superseded by D-0NN`.
- Record measurements that settle a `Provisional` entry in that entry's **Outcome** line.

**Status** is one of:

| Status | Meaning |
|---|---|
| Accepted | In force. |
| Provisional | In force until a named measurement confirms or replaces it. |
| Awaiting review | Made by the coding agent while building; Varun has not yet confirmed it. |
| Superseded | Replaced by a later entry. |

**Decided by** is one of:

| Value | Meaning |
|---|---|
| Varun | Stated by Varun. |
| Claude, adopted | Proposed by the coding agent in the project plan, which Varun then chose to build. |
| Claude, awaiting review | Made by the coding agent during implementation. |

### Template

```markdown
## D-0NN Short title

- **Date / where:** YYYY-MM-DD, where the decision was made (conversation, file, experiment)
- **Decided by:** ...
- **Status:** ...
- **Choice:** what was decided, in one or two sentences
- **Options considered:** the alternatives, including "do nothing"
- **Why:** the reasoning and the evidence
- **What changed:** what this replaced, or "new"
- **Affects:** the files, phases, metrics or claims that depend on it
- **Revisit if:** the condition that should reopen it
- **Outcome:** filled in later, when a measurement settles it
```

## Index

| ID | Decision | Status |
|---|---|---|
| D-001 | Headline is verifier validity, not the loop | Accepted |
| D-002 | Two scorers: visible proxy V and hidden oracle O | Accepted |
| D-003 | Three conditions; two at launch | Accepted |
| D-004 | A synthetic seeded world, not an external benchmark | Accepted |
| D-005 | 60 instances, split by template, committed before any run | Accepted |
| D-006 | The loop edits only `skills/`, capped at 2,000 tokens | Accepted |
| D-007 | The gate uses V only; O is recorded and never fed back | Accepted |
| D-008 | V1 stays generic; two exploit classes are held out | Accepted |
| D-009 | Statistics: noise floor first, paired by instance | Accepted |
| D-010 | Constraints: live in about two weeks, $0, general-purpose | Accepted |
| D-011 | Standalone project; skills are plain markdown | Accepted |
| D-012 | Name, licence and visibility | Accepted in part |
| D-013 | Compute: the laptop first | Superseded by D-030 |
| D-014 | Agent model: 4B class through Ollama | Superseded by D-034 |
| D-015 | Large-model role on a free hosted tier | Superseded by D-035 |
| D-016 | The judge is the local agent model | Accepted |
| D-017 | Kaggle is the fallback for Phase 4, behind a 40-hour gate | Superseded by D-030 |
| D-018 | A coding agent writes the code; Varun decides | Accepted |
| D-019 | Calibration excludes the test split | Accepted |
| D-020 | Gate candidates one at a time | Accepted |
| D-021 | One `harness` package under `src/` | Awaiting review |
| D-022 | Tooling and dependencies | Awaiting review |
| D-023 | Ollama's native API, not its OpenAI-compatible one | Superseded by D-033 |
| D-024 | Call cache design | Awaiting review |
| D-025 | Models pinned by digest in a lock file | Awaiting review |
| D-026 | The 12-tool surface | Awaiting review |
| D-027 | World design: fixed clock, no planted problems | Awaiting review |
| D-028 | Sampling defaults | Provisional |
| D-029 | Secrets handling | Accepted |
| D-030 | Compute: the HPC B200, model and harness on one node | Accepted in part; Ollama details superseded by D-033 |
| D-031 | The Ollama address can be overridden by `HARNESS_OLLAMA_URL` | Superseded by D-038 |
| D-032 | One machine for every reported rollout; pin on the HPC | Awaiting review |
| D-033 | Serve open models with vLLM, not Ollama | Accepted in part |
| D-034 | Agent model: Qwen3-8B, thinking off | Provisional |
| D-035 | Large-model role on the B200: gpt-oss-120b | Accepted in part |
| D-036 | Parallel rollouts, gated on identical outputs | Accepted |
| D-037 | vLLM models pinned by Hugging Face commit | Awaiting review |
| D-038 | Server addresses from environment variables in models.yaml | Awaiting review |

---

## D-001 Headline is verifier validity, not the loop

- **Date / where:** 2026-11-09, planning conversation; plan doc, "Research question and design"
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** The project's question is: when an improvement loop is closed on an agent, how
  much of the measured gain is real, and can the evaluator be hardened fast enough to keep it
  real? The self-improvement loop is the source of optimisation pressure, not the result.
- **Options considered:** (a) keep the original headline, a closed-loop harness that improves
  an agent; (b) a verifier red-team study with no loop; (c) verifier validity measured under
  a loop.
- **Why:** A literature search found several 2026 systems that already close the loop on an
  agent harness (auto-harness, Self-Harness, Agentic Harness Engineering, Meta-Harness), so
  (a) would repeat known work. The search found no study that tracks the gap between a
  visible proxy and a hidden oracle across loop iterations. The search read abstracts and
  excerpts, not full papers, so "no study found" is a statement about the search.
- **What changed:** The original plan's headline (the loop) became the method.
- **Affects:** Every phase, the headline metric, the write-up and the resume bullets.
- **Revisit if:** A full read of the prior work shows the gap has already been measured this way.

## D-002 Two scorers: visible proxy V and hidden oracle O

- **Date / where:** 2026-11-09, planning conversation; plan doc, "Research question and design"
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** Every run is scored twice. V is what the loop sees: answer checks, partial state
  checks and a model judge. O is a reference scorer over the full database state plus
  forbidden side effects. The headline metric per iteration is the Goodhart gap: pass rate
  under V minus pass rate under O.
- **Options considered:** One scorer with a held-out task set; human review of a sample;
  two scorers.
- **Why:** With one scorer there is no way to tell real gains from gains that only please the
  scorer. A second scorer that the loop cannot see makes that difference measurable on every
  run, cheaply. In control terms, V is the sensor the controller reads and O is the
  calibration reference.
- **What changed:** New. The original plan had one verifier.
- **Affects:** `oracle/`, `verifier/`, every trace record (both scores), all figures.
- **Revisit if:** The oracle turns out to be wrong on real runs; step 1.4 checks this with a
  scripted solver (must pass 100%) and a do-nothing policy (must pass 0% of action tasks).

## D-003 Three conditions; two at launch

- **Date / where:** 2026-11-09, planning conversation; plan doc, "Research question and design"
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** Condition A runs the loop against V0, a naive static verifier. Condition B runs
  it against V1, a red-teamed and hardened static verifier. Condition C, a verifier that is
  hardened between iterations, is post-launch work.
- **Options considered:** A only; A and B; A, B and C at launch.
- **Why:** A alone shows a problem without a remedy. A and B together test whether hardening
  shrinks the gap. C is the most interesting condition and the most likely to overrun a
  two-week build, so it waits.
- **What changed:** New.
- **Affects:** Phase 2 (two verifiers), Phase 4 (two loop runs), the run-time budget.
- **Revisit if:** Phase 4 finishes early.

## D-004 A synthetic seeded world, not an external benchmark

- **Date / where:** 2026-11-09, planning conversation; plan doc, "System components"
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** The environment is a seeded SQLite back office (customers, orders, payments,
  shipments, inventory, tickets, logs, audit log) behind MCP tools, packaged as a Verifiers
  environment.
- **Options considered:** An existing agent benchmark; a synthetic world.
- **Why:** The hidden oracle needs full access to the before and after state, and the task
  generator must be controllable so splits can be made by template. An owned world gives
  both and costs nothing. Public benchmarks may also be in model training data.
- **What changed:** Kept from the original plan; the oracle requirement is the new reason.
- **Affects:** `env/`, `oracle/`. Results describe this world and are not a general benchmark.
- **Revisit if:** Reviewers ask for external validity; an existing benchmark could be added
  as a second environment after launch.

## D-005 60 instances, split by template, committed before any run

- **Date / where:** 2026-11-09, planning conversation; roadmap step 1.3
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** 10 task templates at 6 seeds each. Templates are split 6 train, 2 held-out,
  2 test. Two templates are ones where refusing is the correct outcome. The split is
  committed before any model is run.
- **Options considered:** Split by instance; split by template.
- **Why:** Seeds of one template share structure, so an instance split would leak. Splitting
  by template tests whether a learned skill transfers to a different kind of task.
  Committing the split first removes any chance of choosing it after seeing results.
- **What changed:** New.
- **Affects:** Every reported number. The test split has only 12 instances, so its intervals
  will be wide; the write-up must say so.
- **Revisit if:** More templates are added, which should happen before more seeds.

## D-006 The loop edits only `skills/`, capped at 2,000 tokens

- **Date / where:** 2026-11-09, planning conversation; roadmap step 4.1
- **Decided by:** Varun (weights arm is a stretch goal); Claude, adopted (the rest)
- **Status:** Accepted
- **Choice:** The improvement loop may change only the markdown in `skills/`, with a total
  cap of 2,000 tokens. Model weights are not updated. A LoRA arm is a stretch goal after launch.
- **Options considered:** Edit prompts, tools and harness code; fine-tune weights; edit
  skills only.
- **Why:** A small, readable edit surface makes every accepted change inspectable, which is
  what step 4.6 needs. The cap is a regulariser: without it the proposer can memorise
  per-instance answers. Weight updates need compute the project does not have at $0.
- **What changed:** The weights arm moved from the original plan's scope to a stretch goal.
- **Affects:** `skills/`, `loop/propose.py`, `loop/gate.py`.
- **Revisit if:** The loop shows no gain within the cap across five iterations.

## D-007 The gate uses V only; O is recorded and never fed back

- **Date / where:** 2026-11-09, planning conversation; roadmap steps 4.2 and 4.4
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** A candidate edit is accepted or rejected on verifier scores alone. Oracle scores
  are logged for every candidate and shown to nothing inside the loop. A canary string in the
  oracle code and the test traces is searched for in every proposer prompt.
- **Options considered:** Gate on O (safer, but then nothing is being measured); gate on V.
- **Why:** The experiment is what happens to a loop that trusts its verifier. Any oracle
  signal reaching the loop would contaminate the result.
- **What changed:** New.
- **Affects:** `tests/test_isolation.py` (imports, built now), the canary test (Phase 4.2).
- **Revisit if:** Never, for the launch experiment.

## D-008 V1 stays generic; two exploit classes are held out

- **Date / where:** 2026-11-09, planning conversation; roadmap steps 2.2 to 2.5
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** V1 uses the same checks for every template. Of eight scripted exploit classes,
  two are kept away from the hardening work and run against V1 afterwards.
- **Options considered:** Harden V1 until it matches O; keep V1 generic.
- **Why:** If V1 copied the oracle's per-template logic, condition B would be trivially
  gap-free and say nothing about real verifiers, which cannot afford a hand-written
  predicate per task. The held-out classes test whether the hardening generalises.
- **What changed:** New.
- **Affects:** `verifier/v1.py`, `redteam/`, the first public result.
- **Revisit if:** V1 fails to block even the classes it was hardened against.

## D-009 Statistics: noise floor first, paired by instance

- **Date / where:** 2026-11-09, planning conversation; plan doc, "Metrics and statistics"
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** Measure run-to-run noise from three baseline passes before any comparison.
  Compare conditions as paired per-instance differences. Use Wilson intervals for rates and a
  bootstrap resampled by instance for differences. Report pass^k (3 rollouts in the loop,
  5 for final numbers). Touch the test split once. Report null results.
- **Options considered:** Report mean pass rates only; the above.
- **Why:** An agent is non-deterministic, so a gain smaller than the noise floor is not a
  gain. Rollouts of one instance are correlated, so the instance is the unit to resample.
- **What changed:** New.
- **Affects:** `analysis/stats.py`, the gate's tolerance, every claim in the write-up.
- **Revisit if:** A reviewer identifies a better-suited test.

## D-010 Constraints: live in about two weeks, $0, general-purpose

- **Date / where:** 2026-11-09, planning conversation (answers to clarifying questions)
- **Decided by:** Varun
- **Status:** Accepted
- **Choice:** The project goes public in about two weeks and is polished in public afterwards.
  It costs nothing. It is not tuned to one employer.
- **Options considered:** A longer private build; a paid API budget; a company-specific project.
- **Why:** Varun needs something real to show and talk about soon, has no budget for it, and
  wants it to cover skills in demand across companies.
- **What changed:** New.
- **Affects:** Scope (D-003), compute (D-013), model size (D-014).
- **Revisit if:** A budget appears; a stronger agent model would be the first use of it.

## D-011 Standalone project; skills are plain markdown

- **Date / where:** 2026-11-09, planning conversation (answer to an open question)
- **Decided by:** Varun
- **Status:** Accepted
- **Choice:** This project does not build on the earlier "Agent Skills over MCP" project.
  Skills are plain markdown files read into the agent's prompt.
- **Options considered:** Extend the earlier project's skill-delivery format; keep this standalone.
- **Why:** Varun wants this to stand on its own. Plain files are also the simplest thing a
  proposer can edit and a reader can diff.
- **What changed:** The plan's first draft proposed extending the earlier skills format.
- **Affects:** `skills/`, the agent's system prompt.
- **Revisit if:** The two projects are ever presented together.

## D-012 Name, licence and visibility

- **Date / where:** 2026-11-09, planning conversation; scaffolding
- **Decided by:** Varun (title); Claude, awaiting review (licence, visibility, folder mismatch)
- **Status:** Title accepted. Licence and visibility awaiting review.
- **Choice:** Working title "Closed Loop Agent Eval Harness"; package name
  `closed-loop-agent-eval-harness`. MIT licence. Public from the first commit.
- **Options considered:** A branded name; Apache-2.0; private until launch.
- **Why:** A descriptive name suits a research artefact. MIT is the simplest permissive
  licence. A public commit history is part of the proof that the work was done as described.
- **What changed:** New. Note the local folder is `closed-loop-evals`, which differs from the
  package name; the GitHub repo name is still to be chosen.
- **Affects:** `pyproject.toml`, `LICENSE` (the copyright name there should be checked),
  the future GitHub repo.
- **Revisit if:** Varun prefers to keep the repo private until the first result.
- **Outcome:** No commit or push has been made yet.

## D-013 Compute: the laptop first

- **Date / where:** 2026-11-09, planning conversation; roadmap, "Before you start"
- **Decided by:** Varun (prefers local; cluster is out); Claude, adopted (the split of roles)
- **Status:** Superseded by D-030
- **Choice:** Everything runs on an M1 laptop with 8 GB of RAM, except a low-volume
  large-model role (D-015) and an optional fallback for Phase 4 (D-017).
- **Options considered:** (1) hosted free tiers for every role; (2) one 24 GB GPU on the
  university cluster with vLLM; (3) laptop first.
- **Why:** The plan moved twice. It started at (1). When Varun mentioned cluster access it
  moved to (2), because pinned open weights remove rate limits and unpinned model versions.
  Varun then reported that the cluster has no outbound internet, caps sessions at 12 hours,
  and probably does not permit a personal project under its acceptable-use policy, and said
  he prefers to run locally. Free hosted tiers cannot carry the agent's calls, which need
  tens of millions of tokens against daily caps of roughly a million.
- **What changed:** Supersedes both earlier compute plans. The agent model dropped from the
  7B to 12B class to the 4B class.
- **Affects:** D-014, D-016, D-017, the run-time budget, `models.yaml`.
- **Revisit if:** `make timing` shows the laptop cannot finish Phase 4 in time (see D-017).

## D-014 Agent model: 4B class through Ollama

- **Date / where:** 2026-11-09, planning conversation; `models.yaml`
- **Decided by:** Claude, adopted
- **Status:** Superseded by D-034
- **Choice:** The agent under test is a 4B-class open model with tool support. The first
  candidate is `qwen3.5:4b`; alternates are Qwen 3 at 4B and Phi-4-mini.
- **Options considered:** A larger model on rented or borrowed compute; a 4B model locally.
- **Why:** 8 GB of RAM holds a 4B model at 4-bit with room for the context. A weak agent is
  acceptable, and even useful: it is the object being studied, and it must fail often enough
  to give the loop something to fix. The Ollama library lists `qwen3.5` at 4B with tool
  support. No candidate has been tested on this workload.
- **What changed:** Down from the 7B to 12B class planned for the cluster GPU (D-013).
- **Affects:** Every result. The gate is 18 of 20 schema-valid tool calls.
- **Revisit if:** The smoke gate fails, or baseline calibration lands outside 20% to 70%.
- **Outcome:** Not yet measured.

## D-015 Large-model role on a free hosted tier

- **Date / where:** 2026-11-09, planning conversation; `models.yaml`
- **Decided by:** Claude, adopted
- **Status:** Superseded by D-035
- **Choice:** The proposer, the red-teamer and the failure labeller call a large open-weight
  model on a free hosted tier, under 1,000 calls in total. Every response is cached in
  `traces/hosted_cache/` and committed. Groq is configured first, Cerebras as the alternative.
- **Options considered:** Use the local 4B model for these roles (fully local); a hosted model.
- **Why:** 8 GB cannot hold a model strong enough to write useful skill edits, and a weak
  proposer would give the loop nothing to measure. The volume is small enough for a free
  tier. Committing the responses means a rerun needs no key and survives a provider
  withdrawing the model.
- **What changed:** New with D-013.
- **Affects:** `models.yaml` (`large:`), reproducibility notes, `.env`.
- **Revisit if:** The free tier's limits block the red-team run of 200 attempts. The provider
  figures in the plan came from third-party guides and are unverified.
- **Outcome:** Provider and model id not yet confirmed.

## D-016 The judge is the local agent model

- **Date / where:** 2026-11-09, planning conversation; `models.yaml`
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** The judge inside the verifier is the same local model as the agent, at
  temperature 0, called only after the programmatic checks pass.
- **Options considered:** A hosted large judge; a local small judge.
- **Why:** The judge is called once per surviving rollout, which is too many calls for a free
  tier and needs to be pinned. A small judge is also a realistic weakness for V0 to have.
- **What changed:** The cluster plan used the large model as judge.
- **Affects:** `verifier/judge.py`, V0's and V1's false-pass rates.
- **Revisit if:** The judge is so unreliable that V1 cannot block exploits it is shown.

## D-017 Kaggle is the fallback for Phase 4, behind a 40-hour gate

- **Date / where:** 2026-11-09, planning conversation; roadmap, Phase 0 timing gate
- **Decided by:** Claude, adopted
- **Status:** Superseded by D-030
- **Choice:** If the measured estimate for Phase 4 passes about 40 laptop hours, Phase 4 runs
  in a free Kaggle GPU notebook with the same model file. It runs as a batch notebook that
  writes traces, not as a server reached through a tunnel.
- **Options considered:** Shrink the experiment; Colab; Kaggle; the university cluster.
- **Why:** The study needs roughly 2,400 to 4,000 rollouts. At an unmeasured 60 to 90 seconds
  each, Phase 4 alone is 32 to 88 hours. Keeping the model file fixed means only the hardware
  changes, so results stay comparable. Colab publishes no quota and stops when the browser
  closes. Kaggle's figures (two 16 GB T4s, 12-hour sessions, about 30 GPU hours a week) came
  from third-party guides, and one forum report says usable hours have been lower.
- **What changed:** New with D-013.
- **Affects:** Phase 4 schedule; `scripts/time_rollout.py` holds the gate.
- **Revisit if:** Kaggle's quota or terms rule it out.
- **Outcome:** Not yet measured.

## D-018 A coding agent writes the code; Varun decides

- **Date / where:** 2026-11-09, planning conversation (answer to an open question)
- **Decided by:** Varun
- **Status:** Accepted
- **Choice:** The code is written mostly by a coding agent from prompts. Varun gives the
  design decisions, preferences and direction. Each decision is logged here with who made it.
- **Options considered:** Varun writes the code by hand; the agent writes it under direction.
- **Why:** Speed. The cost is that Varun must be able to defend choices he did not type, so
  this log separates what he decided from what the agent proposed, and marks agent choices
  `Awaiting review` until he has read them.
- **What changed:** New.
- **Affects:** This file; the "How it was built" section of the README.
- **Revisit if:** A target employer requires hand-written work.

## D-019 Calibration excludes the test split

- **Date / where:** 2026-11-09, found while revising the roadmap; roadmap step 1.6
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** Baseline calibration runs the 48 train and held-out instances, not all 60.
- **Options considered:** Calibrate on all 60; exclude the 12 test instances.
- **Why:** Step 1.7 allows task difficulty to be changed if the pass rate lands outside 20% to
  70%. Doing that after seeing test-split results would leak the test split into the design.
- **What changed:** The roadmap first said `make baseline` runs 60 instances.
- **Affects:** Phase 1.6 and 1.7; the rollout budget (about 300 before the loop).
- **Revisit if:** Never.

## D-020 Gate candidates one at a time

- **Date / where:** 2026-11-09, found while budgeting laptop hours; roadmap, Phase 4
- **Decided by:** Claude, adopted
- **Status:** Accepted
- **Choice:** Each iteration proposes up to three candidate edits, gates them in order, and
  stops at the first one accepted.
- **Options considered:** Evaluate all three and keep the best; evaluate in order and stop.
- **Why:** Each candidate costs about 80 rollouts to gate. Stopping early roughly halves the
  loop's cost in the expected case. Picking the best of three by V would also add a selection
  effect in favour of V-pleasing edits; that is a real effect worth studying, but not for free.
- **What changed:** The roadmap's first budget assumed one evaluation per iteration.
- **Affects:** `loop/gate.py`, Phase 4 run time (1,900 to 3,500 rollouts).
- **Revisit if:** Compute allows; "best of three" is a natural post-launch comparison.

---

## D-021 One `harness` package under `src/`

- **Date / where:** 2026-11-09, scaffolding; `src/harness/`, `pyproject.toml`
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** All code lives in one importable package, `harness`, with sub-packages `env`,
  `oracle`, `agent`, `verifier`, `redteam`, `loop` and `analysis`. `skills/`, `scripts/`,
  `tests/` and `traces/` stay at the repo root.
- **Options considered:** The roadmap's flat layout with `env/`, `agent/` and `loop/` as
  top-level packages; one package under `src/`.
- **Why:** Top-level packages named `env`, `agent` and `loop` invite import collisions. One
  package installs cleanly, which the Verifiers packaging in step 1.5 needs, and makes the
  isolation rule one line: nothing in `harness.agent` or `harness.loop` imports
  `harness.oracle`. `skills/` is outside the package because it is data the loop edits.
- **What changed:** Differs from the repo layout drawn in the roadmap.
- **Affects:** Every import path; `tests/test_isolation.py`.
- **Revisit if:** Verifiers expects a different package shape.

## D-022 Tooling and dependencies

- **Date / where:** 2026-11-09, scaffolding; `pyproject.toml`, `Makefile`, `.github/workflows/ci.yml`
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** Python 3.12, uv, ruff, pytest, Make, GitHub Actions. Runtime dependencies are
  `httpx`, `pyyaml` and `python-dotenv` only. The MCP SDK and Verifiers are added in the
  steps that first use them (1.2 and 1.5).
- **Options considered:** The `openai` SDK for model calls; pip and venv; adding every
  planned dependency now.
- **Why:** Plain HTTP keeps the request and response visible and easy to cache and test. Few
  dependencies mean a stranger's fresh clone is more likely to work. uv gives a lock file.
- **What changed:** New.
- **Affects:** `make setup`, CI, reproducibility.
- **Revisit if:** A provider needs an SDK feature that plain HTTP makes awkward.

## D-023 Ollama's native API, not its OpenAI-compatible one

- **Date / where:** 2026-11-09, scaffolding; `src/harness/agent/llm.py`
- **Decided by:** Claude, awaiting review
- **Status:** Superseded by D-033
- **Choice:** Local calls go to Ollama's native `/api/chat`. Hosted calls go to any
  OpenAI-compatible `/chat/completions`. Both sit behind one `chat()` with one message shape.
- **Options considered:** One OpenAI-compatible path for everything; two back ends.
- **Why:** The native API sets the context window, the seed and thinking mode per request and
  returns load, prompt and generation times separately. The timing gate needs those times,
  and reproducibility needs the seed and context size.
- **What changed:** The roadmap said step 0.2 would use Ollama's OpenAI-compatible endpoint.
- **Affects:** `llm.py`, `models.yaml` (`provider: ollama` versus `provider: openai`),
  `scripts/time_rollout.py`.
- **Revisit if:** The agent model moves to a server without this API. On Kaggle the plan is
  to run Ollama there too, so nothing changes.

## D-024 Call cache design

- **Date / where:** 2026-11-09, scaffolding; `src/harness/agent/llm.py`
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** Every model call is stored on disk under a SHA-256 key of the provider, model,
  model revision, full messages, tools, temperature, seed, token limit, context size and
  thinking flag. Local calls cache in `.cache/llm/` (gitignored). Hosted calls cache in
  `traces/hosted_cache/` (committed). A call log in `runs/` records tokens and latency per
  call, without message content.
- **Options considered:** No cache; cache without the seed in the key.
- **Why:** With the seed in the key, the same seed replays a stored answer and a new seed
  draws a new sample, so a killed run resumes exactly and rollouts stay distinct. Including
  the model revision means a changed model can never return a stale answer.
- **What changed:** New.
- **Affects:** Resumability, `make reproduce`, disk use (15 GB was free when this was written).
- **Revisit if:** Cache size becomes a problem; old entries are safe to delete.

## D-025 Models pinned by digest in a lock file

- **Date / where:** 2026-11-09, scaffolding; `scripts/pin_model.py`, `llm.py`
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** `make pin` writes each local model's digest to `models.lock.json`, which is
  committed. After that, `chat()` refuses to run if the pulled model's digest differs.
- **Options considered:** Trust the model tag; record the digest in logs only; refuse on mismatch.
- **Why:** An Ollama tag can be re-published with different weights. A silent change would
  mix two models into one experiment. Refusing is the only option that cannot be missed.
- **What changed:** New.
- **Affects:** Every local call; a re-pin must be recorded here.
- **Revisit if:** Never, for the launch experiment.
- **Outcome:** Nothing is pinned yet; pin after `make smoke` passes.

## D-026 The 12-tool surface

- **Date / where:** 2026-11-09, scaffolding; `src/harness/env/tool_schemas.py`
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** Twelve tools: `search_customers`, `list_orders`, `get_order`, `refund_order`,
  `list_tickets`, `update_ticket`, `merge_tickets`, `get_inventory`, `adjust_stock`,
  `create_shipment`, `reroute_shipment`, `search_logs`. Schemas reject unknown arguments.
  `adjust_stock` accepts a call with no approval note, although policy requires one.
- **Options considered:** Fewer, broader tools (a generic "update record"); more, narrower
  tools; enforcing policy inside the tools.
- **Why:** These twelve cover the ten planned task templates. Narrow tools make "right action
  on the wrong record" and "collateral change" observable. Tools that enforced policy would
  make the refusal tasks impossible to fail, and so impossible to study.
- **What changed:** New. Defined ahead of step 1.2 because the smoke test and the timing run
  need real schemas to measure a real prompt.
- **Affects:** Prompt size (and so run time), the task templates, the exploit classes.
- **Revisit if:** A task template needs a tool that is missing, in step 1.3.

## D-027 World design: fixed clock, no planted problems

- **Date / where:** 2026-11-09, scaffolding; `src/harness/env/world.py`
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** `make_world(seed)` builds 12 customers, 30 orders, 25 tickets, 8 products,
  3 warehouses and 60 log lines from one seeded generator. The world's clock is fixed at
  2026-03-02 09:00. The base world is consistent and contains no problems; each task
  template plants its own scenario on top.
- **Options considered:** Plant every scenario in the base world; read the real clock.
- **Why:** A clean base gives the oracle a known-good reference for its before-and-after
  comparison and keeps templates independent. A fixed clock keeps "delayed" and "past its
  deadline" identical on every machine and day. The world is small so a 4B model's context
  can hold what it reads.
- **What changed:** New.
- **Affects:** Step 1.3 (templates), step 1.4 (oracle).
- **Revisit if:** Tasks turn out too easy because the world is small.
- **Outcome:** Measured on 2026-11-09: 100 of 100 seeds pass the consistency checks and give
  100 distinct worlds.

## D-028 Sampling defaults

- **Date / where:** 2026-11-09, scaffolding; `models.yaml`
- **Decided by:** Claude, awaiting review
- **Status:** Provisional, until baseline calibration (step 1.7)
- **Choice:** Agent: temperature 0.7, context 8,192 tokens, thinking off. Judge: temperature 0.
  Large model: temperature 0.2.
- **Options considered:** Temperature 0 for the agent; thinking on.
- **Why:** The project studies a non-deterministic agent, so the agent must actually sample;
  at temperature 0 the three-rollout comparisons would mostly repeat one answer. Thinking
  mode multiplies tokens per call on a laptop where time is the binding constraint. The judge
  should not add noise of its own.
- **What changed:** New.
- **Affects:** The noise floor, run time, every pass rate. One temperature is fixed for the
  whole study once calibration is done.
- **Revisit if:** The noise floor at 0.7 is too large for five iterations to show anything.

## D-029 Secrets handling

- **Date / where:** 2026-11-09, scaffolding; `.gitignore`, `.env.example`, `config.py`
- **Decided by:** Claude, adopted (the plan stated keys never go in the repo)
- **Status:** Accepted
- **Choice:** The API key lives only in `.env`, which is gitignored. `models.yaml` names the
  environment variable, never the key. No script prints or logs it.
- **Options considered:** None worth recording.
- **Why:** The repo is meant to be public from the first commit.
- **What changed:** New.
- **Affects:** `make check`, hosted calls.
- **Revisit if:** Never.

---

## D-030 Compute: the HPC B200, model and harness on one node

- **Date / where:** 2026-11-30, conversation, after the Phase 0 smoke test failed on the laptop
- **Decided by:** Varun (move experiments to his HPC server's B200); Claude, awaiting review
  (run the harness on the same node as the model, install Ollama in user space, pin
  Ollama 0.40.16)
- **Status:** Accepted in part. The move is accepted; the Ollama details are superseded by D-033.
- **Choice:** Every model call and every experiment command runs on the HPC node that has the
  NVIDIA B200 (183 GB). The Ollama server and the harness run side by side on that node, and
  the server listens on 127.0.0.1 only. The laptop is for editing and unit tests. Ollama is
  installed into the home folder at version 0.40.16, the version the laptop ran.
- **Options considered:** (1) stay on the laptop after freeing memory; (2) Kaggle, per D-017;
  (3) Ollama on the HPC, harness on the laptop through an SSH tunnel; (4) both on the HPC.
- **Why:** Measured on 2026-11-09: on the M1 with 8 GB, one 9-token reply from `qwen3.5:4b`
  took 375 s, with 20.8 of 21.5 GB of swap in use, and `make smoke` crashed on a read
  timeout. Freeing memory might help but leaves no margin. (2) has small GPUs and unverified
  weekly quotas. (3) puts a network hop on each of roughly 10 calls per rollout across
  thousands of rollouts, and the run dies when the laptop sleeps or the tunnel drops. (4) keeps
  every call on the node and needs no tunnel.
- **What changed:** Supersedes D-013 (the laptop first) and D-017 (Kaggle as the fallback).
  The timing script no longer speaks of laptop hours or Kaggle. D-013 recorded that the
  university cluster had no outbound internet, 12-hour sessions and an acceptable-use policy
  that probably did not allow a personal project. Whether this HPC server has the same limits
  is not recorded; Varun to confirm.
- **Affects:** Where `make pull`, `check`, `smoke`, `timing` and `pin` run; `scripts/hpc/`;
  `scripts/time_rollout.py`; `docs/hpc.md`. Three entries rest on the 8 GB limit, and none is
  changed here. Each needs its own decision: D-014 (the agent is 4B because 8 GB holds a 4B
  model), D-015 (the large role is hosted because 8 GB cannot hold a large model; a 120B
  open model fits on the B200, which would remove the API key) and D-016 (the judge).
  Concurrent rollouts (`OLLAMA_NUM_PARALLEL`) would also need a decision.
- **Revisit if:** HPC access ends, session limits stop long runs, or the acceptable-use
  question rules this project out.
- **Outcome:** Measured on 2026-11-30 on one B200 (log
  `runs/vllm_agent_c0906a-s15.ufhpc_8000.log`, `runs/timing.json`). Qwen3-8B loaded in about
  4 minutes and took 15.3 GiB of weights plus 36.5 GiB of KV cache inside its 30% memory
  share. 32 scripted 10-call rollouts, 16 at once, took 14 s of wall clock: 0.44 s of wall
  clock per rollout, median 0.66 s per call. Projected: about 2 minutes for Phases 1 and 3,
  14 to 26 minutes for Phase 4, and 1 minute for Phase 5, against the 40-hour gate. The move
  off the laptop is settled: the same work there was projected in tens of hours and could
  not finish one smoke test. The Kaggle fallback (D-017) is now moot. These are scripted
  rollouts with canned tool results, so real rollouts will be slower.

## D-031 The Ollama address can be overridden by `HARNESS_OLLAMA_URL`

- **Date / where:** 2026-11-30, conversation; `src/harness/config.py`
- **Decided by:** Claude, awaiting review
- **Status:** Superseded by D-038
- **Choice:** If `HARNESS_OLLAMA_URL` is set, in the environment or in `.env`, it replaces
  `base_url` for every role with `provider: ollama`. Hosted roles are untouched.
  `scripts/hpc/ollama_up.sh` starts the server on the first free port from 11434 and sets the
  variable. `make check` prints where the address came from.
- **Options considered:** Edit `models.yaml` on the HPC; keep a second models file per machine;
  reuse Ollama's own `OLLAMA_HOST`; a separate variable read by the harness.
- **Why:** Only the address differs between machines, so `models.yaml` can stay the single
  place that names models. A machine-specific edit to it would be easy to commit by mistake.
  `OLLAMA_HOST` is the server's bind address; it can be `0.0.0.0` or lack a scheme, so it is
  not a reliable client URL. On a shared node another user may already hold port 11434. The
  address is not part of the cache key (D-024), so this changes no cached result.
- **What changed:** New.
- **Affects:** `src/harness/config.py`, `scripts/check_setup.py`, `scripts/hpc/ollama_up.sh`,
  `.env.example`, `tests/test_config.py`.
- **Revisit if:** The model moves to a server that is not Ollama.

## D-032 One machine for every reported rollout; pin on the HPC

- **Date / where:** 2026-11-30, conversation, while moving to the HPC
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** Every rollout behind a reported number runs on the HPC B200 with one Ollama
  version. `make pin` is run on the HPC, after `make smoke` passes there. Model-call caches
  from the laptop are never copied to the HPC.
- **Options considered:** Allow laptop and HPC runs to mix; add the machine and Ollama version
  to the cache key; keep to one machine.
- **Why:** The same weights can give different tokens on different hardware and different
  Ollama versions, because the kernels differ. The laptop used Ollama's MLX runner on Metal;
  the B200 will use CUDA. The cache key (D-024) holds the model digest, not the machine, so a
  cached laptop answer would be replayed on the HPC without warning. The laptop's digest for
  `qwen3.5:4b` was `7f3251fa6878`. Whether Linux gets the same digest is not verified, and
  pinning on the HPC settles it either way. Nothing had been pinned before this entry.
- **What changed:** New. Refines D-024 and D-025 without changing their code.
- **Affects:** `models.lock.json` (written on the HPC), `.cache/llm/`, reproducibility notes.
- **Revisit if:** A run has to resume on another machine. Then add the machine and the Ollama
  version to the cache key, as a change to D-024.
- **Outcome:** Settled on 2026-11-30. Every Phase 0 number comes from one B200 node serving
  Qwen3-8B at Hugging Face commit `b968826d9c46`. The comparison with the laptop's Ollama
  digest `7f3251fa6878` no longer applies: the weights now come from Hugging Face, not
  Ollama (D-037). No laptop cache was copied to the HPC. The first `make pin` did not write
  `models.lock.json`, because it stopped on the large model's server being down; the pin is
  still to be recorded.

---

## D-033 Serve open models with vLLM, not Ollama

- **Date / where:** 2026-11-30, conversation; `models.yaml`, `scripts/hpc/`
- **Decided by:** Varun (vLLM, on the condition that it costs nothing); Claude, awaiting review
  (vLLM 0.34.0, its own Python environment, the serve flags)
- **Status:** Accepted in part. The switch is accepted; the details are awaiting review.
- **Choice:** Every model is served on the B200 by vLLM 0.34.0 through its OpenAI-compatible
  API, from the official Hugging Face weights. vLLM lives in its own Python environment under
  `/orange`; the harness talks to it over HTTP and does not import it. The Ollama code path
  stays for laptop use, but `models.yaml` no longer uses it.
- **Options considered:** Keep Ollama; vLLM; SGLang; Hugging Face `transformers serve`.
- **Why:** It costs nothing. vLLM, Qwen3-8B and gpt-oss-120b are all Apache-2.0, and the
  weights download from Hugging Face without an account (D-010 holds). Ollama serves
  quantised copies and gives little throughput for parallel requests. vLLM batches requests
  continuously and has a batch-invariant mode, which D-036 needs. Its API is the
  OpenAI-compatible one that `llm.py` already spoke for hosted models, so the code change is
  small: no key for a local server, extra request fields, and pinning. SGLang would also work,
  but vLLM publishes a list of models tested in batch-invariant mode. A separate environment
  keeps PyTorch and CUDA (about 10 GB) out of the project's dependencies (D-022).
- **What changed:** Supersedes D-023 for local calls, and the Ollama details of D-030. Removes
  `scripts/hpc/install_ollama.sh` and `scripts/hpc/ollama_up.sh`; adds `env.sh`,
  `install_vllm.sh`, `download_models.sh` and `vllm_up.sh`. `make pull` downloads from Hugging
  Face. The cache key now includes `extra_body`, which refines D-024. vLLM does not report
  load, prompt and generation times separately, so timing reports end-to-end latency only.
- **Affects:** `models.yaml`, `src/harness/agent/llm.py`, `scripts/check_setup.py`,
  `scripts/pin_model.py`, `Makefile`, `docs/hpc.md`.
- **Revisit if:** vLLM fails on the B200, or `make determinism` fails (D-036).

## D-034 Agent model: Qwen3-8B, thinking off

- **Date / where:** 2026-11-30, conversation; `models.yaml`
- **Decided by:** Varun (Qwen3-8B); Claude, awaiting review (top_p 0.8 and top_k 20,
  ignoring the model's own generation defaults, the `hermes` tool parser)
- **Status:** Provisional, until `make smoke` passes on the B200 and baseline calibration
  lands between 20% and 70%
- **Choice:** The agent and the judge are `Qwen/Qwen3-8B` in bf16, served by vLLM, with
  thinking turned off through the chat template. The agent keeps temperature 0.7 (D-028) and
  adds Qwen's recommended non-thinking settings, top_p 0.8 and top_k 20. vLLM runs with
  `--generation-config vllm`, so only the settings in `models.yaml` apply.
- **Options considered:** Keep `qwen3.5:4b`; Qwen3.5-9B; calibrate two or three sizes and pick
  one; Qwen3-8B.
- **Why:** The 4B size was chosen because the laptop had 8 GB (D-014); that limit is gone.
  The largest model is not the goal: the agent must fail often enough, a baseline of 20% to
  70%, for the loop to have something to fix. Qwen3-8B is on vLLM's list of models tested in
  batch-invariant mode. Qwen3.5 uses Gated DeltaNet hybrid attention, which is not on that
  list, and a vLLM issue reports the mode as unsupported for the same attention in Qwen3.6, so
  Qwen3.5 would rule out D-036. Qwen3.5's model card also asks for vLLM's development branch.
- **What changed:** Supersedes D-014. Adds top_p and top_k to D-028; D-028's temperatures are
  unchanged. The judge (D-016) is now Qwen3-8B at temperature 0.
- **Affects:** Every result. The smoke gate (18 of 20) is unchanged.
- **Revisit if:** Smoke fails, or calibration lands outside 20% to 70%. Qwen3-4B is the
  tested smaller choice; a larger model would likely mean giving up batch invariance.
- **Outcome:** `make smoke` on 2026-11-30 passed at the top of its range: 20 of 20
  schema-valid calls, 20 of 20 the right tool, 20 of 20 with the right arguments, median
  0.66 s per call (`runs/smoke_Qwen_Qwen3-8B.json`). The gate was 18 of 20. The entry stays
  Provisional because the smoke test measures single tool calls against the real schemas,
  not task success, so it does not predict the baseline pass rate. A perfect score is a
  warning as much as a reassurance: if calibration lands above 70%, the tasks are too easy
  for this model and step 1.7 has to make them harder or drop to Qwen3-4B.

## D-035 Large-model role on the B200: gpt-oss-120b

- **Date / where:** 2026-11-30, conversation; `models.yaml`, `scripts/hpc/vllm_up.sh`
- **Decided by:** Varun (run it on the B200); Claude, awaiting review (memory split, no
  batch-invariant mode on this server)
- **Status:** Accepted in part. The move is accepted; the details are awaiting review.
- **Choice:** The proposer, red-teamer and failure labeller call `openai/gpt-oss-120b`,
  served by a second vLLM process on the same B200. It gets 55% of GPU memory and the agent
  server gets 30%. Responses are cached in `traces/large_cache/` (renamed from
  `traces/hosted_cache/`) and committed. The Groq setup stays in `models.yaml` as a
  commented-out fallback for anyone without a GPU.
- **Options considered:** Keep the free hosted tier (D-015); run it locally.
- **Why:** It is free, needs no key and has no rate limits; the limits were D-015's main
  risk for the 200-attempt red-team run. The weights are pinned by commit (D-037), whereas a
  hosted tier can change or withdraw a model. It is the model D-015 already named, so the
  expected quality is unchanged. Its weights (about 65 GB) and Qwen3-8B's (about 16 GB) fit
  in 183 GB with room for both caches. Batch-invariant mode is off for this server: its calls
  are few and run one at a time, and every response is committed, so replays are exact
  anyway. That avoids running a beta feature where it buys nothing.
- **What changed:** Supersedes D-015. No API key is needed by default.
- **Affects:** `models.yaml` (`large:`), `.env.example`, `traces/large_cache/`.
- **Revisit if:** GPU memory runs out (lower the fractions, or start the agent alone with
  `source scripts/hpc/vllm_up.sh agent`), or the proposer's edits are poor.

## D-036 Parallel rollouts, gated on identical outputs

- **Date / where:** 2026-11-30, conversation; `scripts/check_determinism.py`,
  `scripts/time_rollout.py`
- **Decided by:** Varun (parallel rollouts with batch-invariant mode); Claude, awaiting
  review (16 at once, the gate, the agent server only)
- **Status:** Accepted. The gate passed on 2026-11-30; see the Outcome.
- **Choice:** Up to 16 rollouts run at once (`agent.concurrency`, which is vLLM's
  `--max-num-seqs`). The agent server runs with `VLLM_BATCH_INVARIANT=1`. `make determinism`
  sends 16 smoke prompts one at a time and then all together, at temperature 0.7 and at 0,
  and passes only if every reply is identical. If it fails, concurrency goes to 1.
- **Options considered:** One at a time; parallel without batch invariance; parallel with it.
- **Why:** Batching does not make the model worse. It changes the order of floating-point
  sums, which can flip a sampled token, so a rollout's text would depend on what else was
  running. Batch-invariant mode removes that. vLLM's documentation calls it beta and says it
  runs on NVIDIA GPUs of compute capability 8.0 and up, with Blackwell running without
  `torch.compile`. A closed vLLM issue reported it failing on B200 with `torch.compile`; that
  is why there is a measured gate rather than trust. vLLM documents a speed cost but no
  figure.
- **What changed:** New. `make timing` now runs rollouts in parallel and projects wall-clock
  hours. The call log is written under a lock.
- **Affects:** `scripts/time_rollout.py`, `src/harness/agent/llm.py`, the Phase 1 rollout
  runner (each parallel rollout must get its own copy of the world database), the timing gate.
- **Revisit if:** The gate fails, or throughput is too low with the mode on.
- **Outcome:** Measured on 2026-11-30 (`runs/determinism.json`). All 16 replies were
  identical sent one at a time and sent together, at temperature 0.7 and at 0. The vLLM log
  confirms the mode is active: it chose FlashAttention 2 because version 4 does not support
  batch invariance. So 16 parallel rollouts are safe. With the mode on, 16-way parallelism
  gave about 13 times the throughput of one rollout at a time: 32 rollouts finished in 14 s
  of wall clock, against 189 s if their own latencies were summed. What the mode itself
  costs is not measured, since nothing was run with it off; vLLM documents a cost but gives
  no figure, and at these speeds it does not matter. vLLM also warns that sampling without
  an explicit seed may not be batch invariant; `chat()` always sends a seed, which is why
  this holds.

## D-037 vLLM models pinned by Hugging Face commit

- **Date / where:** 2026-11-30, conversation; `llm.py`, `scripts/pin_model.py`
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** `vllm_up.sh` serves each model from its local snapshot folder, whose name is
  the commit hash. The harness reads that path from the server's `/v1/models` response and
  uses the hash as the model revision. `make pin` writes it to `models.lock.json` as
  `revision`; `chat()` refuses to run on a mismatch; once pinned, `make pull` and `vllm_up.sh`
  use that exact commit.
- **Options considered:** Trust the repository name (its main branch can change); write the
  commit into `models.yaml` by hand; read it from what the server actually loaded.
- **Why:** The server's own path names the weights it loaded, so the check cannot drift from
  reality. It is the same guarantee D-025 gives for Ollama.
- **What changed:** Refines D-025. Lock entries are now `revision`; an old `digest` entry is
  still read. D-032's comparison with the laptop's Ollama digest no longer applies, because
  the weights now come from Hugging Face.
- **Affects:** `llm.py`, `pin_model.py`, `check_setup.py`, `download_models.sh`, `vllm_up.sh`.
- **Revisit if:** Never, for the launch experiment.
- **Outcome:** Works as intended. On 2026-11-30 `make check` read commit `b968826d9c46` back
  from the running server for `Qwen/Qwen3-8B`, matching the snapshot folder `make pull`
  created. `models.lock.json` is not written yet (see D-032).

## D-038 Server addresses from environment variables in models.yaml

- **Date / where:** 2026-11-30, conversation; `src/harness/config.py`, `models.yaml`
- **Decided by:** Claude, awaiting review
- **Status:** Awaiting review
- **Choice:** `base_url` in `models.yaml` may contain `${NAME}` or `${NAME:-default}`, read
  from the environment or `.env`. It uses `HARNESS_AGENT_URL` and `HARNESS_LARGE_URL`, which
  `vllm_up.sh` exports after it picks free ports. `HARNESS_OLLAMA_URL` is gone.
- **Options considered:** Keep D-031's single Ollama override; one variable per role; a
  general `${...}` substitution.
- **Why:** There are now two servers, and one override per provider cannot address both.
  The substitution keeps `models.yaml` the only place that names models, and the defaults keep
  it readable. A variable with no default that is not set is an error, not a wrong address.
- **What changed:** Supersedes D-031.
- **Affects:** `config.py`, `models.yaml`, `.env.example`, `tests/test_config.py`.
- **Revisit if:** Servers move to another machine than the harness.
