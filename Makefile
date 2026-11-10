PY := uv run python

.PHONY: help setup pull check pin smoke timing world test lint fmt \
        baseline redteam collect loop reproduce

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*## "} {printf "  make %-9s %s\n", $$1, $$2}'

# --- Phase 0: setup -------------------------------------------------------

setup: ## Install dependencies into .venv
	uv sync

pull: ## Download the agent model named in models.yaml (about 3 GB)
	ollama pull $$($(PY) -m harness.config agent.model)

check: ## Check Ollama, the agent model, the pin and the hosted API key
	$(PY) scripts/check_setup.py

pin: ## Record the agent model's digest in models.lock.json
	$(PY) scripts/pin_model.py

smoke: ## 20 tool-call prompts against the agent model; gate is 18 valid
	$(PY) scripts/smoke_toolcalls.py

timing: ## Time scripted rollouts and project laptop hours per phase
	$(PY) scripts/time_rollout.py

# --- Phase 1: environment -------------------------------------------------

world: ## Build the seeded world, print its hash, check 100 seeds
	$(PY) -m harness.env.world --seed 0 --check 100

# --- Every phase ----------------------------------------------------------

test: ## Run the unit tests
	uv run pytest

lint: ## Check style and imports
	uv run ruff check .

fmt: ## Format the code
	uv run ruff format .
	uv run ruff check --fix .

# --- Not built yet --------------------------------------------------------

baseline redteam collect loop reproduce:
	@echo "'make $@' is not built yet. See the phase table in README.md."
