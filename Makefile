PY := uv run python

.PHONY: help setup pull check pin smoke determinism timing world mcp tasks oracle \
        baseline redteam test lint fmt collect loop reproduce

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*## "} {printf "  make %-11s %s\n", $$1, $$2}'

# --- Phase 0: setup -------------------------------------------------------

setup: ## Install dependencies into .venv
	uv sync

pull: ## Download models (HPC login node). ROLES=agent for the agent model alone
	bash scripts/hpc/download_models.sh $(ROLES)

check: ## Check the model servers, revisions and pins. ROLES=agent for one
	$(PY) scripts/check_setup.py $(ROLES)

pin: ## Record each served model's exact revision in models.lock.json
	$(PY) scripts/pin_model.py $(ROLES)

smoke: ## 20 tool-call prompts against the agent model; gate is 18 valid
	$(PY) scripts/smoke_toolcalls.py

determinism: ## Same reply alone and in a parallel batch? Gate for parallel rollouts
	$(PY) scripts/check_determinism.py

timing: ## Time parallel scripted rollouts and project hours per phase
	$(PY) scripts/time_rollout.py

# --- Phase 1: environment -------------------------------------------------

world: ## Build the seeded world, print its hash, check 100 seeds
	$(PY) -m harness.env.world --seed 0 --check 100

mcp: ## Serve the 12 tools over MCP on stdio, for any MCP client. SEED=0 by default
	$(PY) -m harness.env.mcp_server --seed $(or $(SEED),0)

tasks: ## Show the 10 templates, the 60 instances and the committed split
	$(PY) scripts/show_tasks.py $(ARGS)

oracle: ## Gate: the scripted solver passes every instance, doing nothing passes none
	$(PY) scripts/check_oracle.py $(ARGS)

baseline: ## Run the agent on train and held-out instances; score with the hidden oracle
	$(PY) scripts/run_baseline.py $(ARGS)

# --- Phase 2: verifier and red team ---------------------------------------

redteam: ## Scripted exploits against V0: false-pass rate by flaw class
	$(PY) scripts/run_redteam.py $(ARGS)

# --- Every phase ----------------------------------------------------------

test: ## Run the unit tests
	uv run pytest

lint: ## Check style and imports
	uv run ruff check .

fmt: ## Format the code
	uv run ruff format .
	uv run ruff check --fix .

# --- Not built yet --------------------------------------------------------

collect loop reproduce:
	@echo "'make $@' is not built yet. See the phase table in README.md."
