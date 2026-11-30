"""models.yaml loading, including the HARNESS_OLLAMA_URL override used on the HPC (D-031)."""

from harness import config
from harness.config import OLLAMA_URL_ENV, load_models

MODELS = """
agent:
  provider: ollama
  base_url: http://localhost:11434
  model: tiny:1b
large:
  provider: openai
  base_url: https://hosted.test/v1
  model: big
  api_key_env: SOME_KEY
"""


def write_models(tmp_path):
    path = tmp_path / "models.yaml"
    path.write_text(MODELS)
    return path


def test_models_yaml_address_is_used_without_override(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)  # no .env here
    monkeypatch.delenv(OLLAMA_URL_ENV, raising=False)
    models = load_models(write_models(tmp_path))
    assert models["agent"].base_url == "http://localhost:11434"


def test_override_replaces_ollama_address_only(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv(OLLAMA_URL_ENV, "http://127.0.0.1:11502/")
    models = load_models(write_models(tmp_path))
    assert models["agent"].base_url == "http://127.0.0.1:11502"  # trailing slash dropped
    assert models["large"].base_url == "https://hosted.test/v1"  # hosted role untouched


def test_override_can_come_from_dotenv(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    # set, then delete: monkeypatch then removes whatever load_dotenv adds, after the test
    monkeypatch.setenv(OLLAMA_URL_ENV, "unused")
    monkeypatch.delenv(OLLAMA_URL_ENV)
    (tmp_path / ".env").write_text(f"{OLLAMA_URL_ENV}=http://127.0.0.1:11600\n")
    models = load_models(write_models(tmp_path))
    assert models["agent"].base_url == "http://127.0.0.1:11600"
