"""Paths and model configuration. Anything that names a model reads it from models.yaml."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
MODELS_FILE = ROOT / "models.yaml"
LOCK_FILE = ROOT / "models.lock.json"
RUNS_DIR = ROOT / "runs"

# "${NAME}" or "${NAME:-default}" inside a models.yaml string is read from the environment
# (or .env). Server addresses use it, because the port differs per machine (D-038).
_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")

LOCAL_PROVIDERS = {"ollama", "vllm"}  # servers on this machine, pinned by revision


@dataclass(frozen=True)
class ModelConfig:
    """One entry of models.yaml."""

    role: str
    # "vllm": a local vLLM server (OpenAI-compatible API, no key, pinned by Hugging Face commit)
    # "openai": any hosted OpenAI-compatible endpoint (needs api_key_env)
    # "ollama": a local Ollama server, native API (the laptop setup, D-023)
    provider: str
    base_url: str
    model: str
    temperature: float = 0.0
    max_tokens: int | None = None
    num_ctx: int | None = None  # context window in tokens (vLLM: --max-model-len)
    think: bool | None = None  # Ollama only: None leaves the model's default
    keep_alive: str | None = None  # Ollama only: how long the model stays loaded
    api_key_env: str | None = None  # name of the environment variable, never the key
    extra_body: dict[str, Any] | None = None  # extra request fields (OpenAI-compatible only)
    concurrency: int = 1  # requests sent at once; vLLM: --max-num-seqs (D-036)
    cache_dir: str = ".cache/llm"
    timeout_s: float = 600.0

    @property
    def cache_path(self) -> Path:
        path = Path(self.cache_dir)
        return path if path.is_absolute() else ROOT / path

    def api_key(self) -> str | None:
        """Read the key from .env or the environment. The value is never logged."""
        if not self.api_key_env:
            return None
        load_dotenv(ROOT / ".env")
        return os.environ.get(self.api_key_env) or None


def expand_env(value: str) -> str:
    """Replace ${NAME} and ${NAME:-default} with values from the environment or .env."""

    def sub(match: re.Match) -> str:
        name, default = match.group(1), match.group(2)
        found = os.environ.get(name)
        if found:
            return found
        if default is not None:
            return default
        raise ValueError(f"models.yaml uses ${{{name}}}, which is not set")

    return _ENV_REF.sub(sub, value)


def load_models(path: Path = MODELS_FILE) -> dict[str, ModelConfig]:
    load_dotenv(ROOT / ".env")
    raw = yaml.safe_load(path.read_text()) or {}
    known = {f.name for f in fields(ModelConfig)} - {"role"}
    models = {}
    for role, entry in raw.items():
        unknown = set(entry) - known
        if unknown:
            raise ValueError(f"{path.name}: unknown keys under '{role}': {sorted(unknown)}")
        entry = {**entry, "base_url": expand_env(entry["base_url"]).rstrip("/")}
        models[role] = ModelConfig(role=role, **entry)
    return models


def load_lock(path: Path = LOCK_FILE) -> dict[str, Any]:
    """Pinned model revisions, written by `make pin`. Empty until the first pin."""
    return json.loads(path.read_text()) if path.exists() else {}


def _main() -> None:
    """`python -m harness.config agent.model` prints one value, for use in scripts."""
    role, key = sys.argv[1].split(".", 1)
    print(getattr(load_models()[role], key))


if __name__ == "__main__":
    _main()
