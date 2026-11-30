"""Paths and model configuration. Anything that names a model reads it from models.yaml."""

from __future__ import annotations

import json
import os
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

# Overrides `base_url` for every Ollama role, so one models.yaml serves the laptop and the
# HPC node, where the server may sit on another port (D-031). Set by scripts/hpc/ollama_up.sh.
OLLAMA_URL_ENV = "HARNESS_OLLAMA_URL"


@dataclass(frozen=True)
class ModelConfig:
    """One entry of models.yaml."""

    role: str
    provider: str  # "ollama" (native API) or "openai" (any OpenAI-compatible endpoint)
    base_url: str
    model: str
    temperature: float = 0.0
    max_tokens: int | None = None
    num_ctx: int | None = None  # Ollama only: context window in tokens
    think: bool | None = None  # Ollama only: None leaves the model's default
    keep_alive: str | None = None  # Ollama only: how long the model stays loaded
    api_key_env: str | None = None  # name of the environment variable, never the key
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


def ollama_url_override() -> str | None:
    """The Ollama address from HARNESS_OLLAMA_URL (environment or .env), if set."""
    load_dotenv(ROOT / ".env")
    url = os.environ.get(OLLAMA_URL_ENV, "").strip().rstrip("/")
    return url or None


def load_models(path: Path = MODELS_FILE) -> dict[str, ModelConfig]:
    raw = yaml.safe_load(path.read_text()) or {}
    known = {f.name for f in fields(ModelConfig)} - {"role"}
    override = ollama_url_override()
    models = {}
    for role, entry in raw.items():
        unknown = set(entry) - known
        if unknown:
            raise ValueError(f"{path.name}: unknown keys under '{role}': {sorted(unknown)}")
        if override and entry.get("provider") == "ollama":
            entry = {**entry, "base_url": override}
        models[role] = ModelConfig(role=role, **entry)
    return models


def load_lock(path: Path = LOCK_FILE) -> dict[str, Any]:
    """Pinned model digests, written by `make pin`. Empty until the first pin."""
    return json.loads(path.read_text()) if path.exists() else {}


def _main() -> None:
    """`python -m harness.config agent.model` prints one value, for use in the Makefile."""
    role, key = sys.argv[1].split(".", 1)
    print(getattr(load_models()[role], key))


if __name__ == "__main__":
    _main()
