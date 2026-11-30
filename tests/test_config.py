"""models.yaml loading: ${VAR:-default} addresses (D-038) and the vLLM fields (D-033, D-036)."""

import pytest

from harness import config
from harness.config import expand_env, load_models

MODELS = """
agent:
  provider: vllm
  base_url: ${HARNESS_AGENT_URL:-http://127.0.0.1:8000/v1}
  model: Org/Model-8B
  extra_body:
    chat_template_kwargs:
      enable_thinking: false
  concurrency: 16
large:
  provider: openai
  base_url: https://hosted.test/v1/
  model: big
  api_key_env: SOME_KEY
"""


@pytest.fixture
def models_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)  # no .env here unless a test writes one
    monkeypatch.delenv("HARNESS_AGENT_URL", raising=False)
    path = tmp_path / "models.yaml"
    path.write_text(MODELS)
    return path


def test_default_address_is_used_when_the_variable_is_unset(models_file):
    models = load_models(models_file)
    assert models["agent"].base_url == "http://127.0.0.1:8000/v1"
    assert models["large"].base_url == "https://hosted.test/v1"  # trailing slash dropped


def test_variable_replaces_the_default(models_file, monkeypatch):
    monkeypatch.setenv("HARNESS_AGENT_URL", "http://127.0.0.1:8013/v1")
    assert load_models(models_file)["agent"].base_url == "http://127.0.0.1:8013/v1"


def test_variable_can_come_from_dotenv(models_file, tmp_path, monkeypatch):
    # set, then delete: monkeypatch then removes whatever load_dotenv adds, after the test
    monkeypatch.setenv("HARNESS_AGENT_URL", "unused")
    monkeypatch.delenv("HARNESS_AGENT_URL")
    (tmp_path / ".env").write_text("HARNESS_AGENT_URL=http://127.0.0.1:8600/v1\n")
    assert load_models(models_file)["agent"].base_url == "http://127.0.0.1:8600/v1"


def test_vllm_fields_are_loaded(models_file):
    agent = load_models(models_file)["agent"]
    assert agent.extra_body == {"chat_template_kwargs": {"enable_thinking": False}}
    assert agent.concurrency == 16


def test_a_required_variable_that_is_missing_is_an_error(monkeypatch):
    monkeypatch.delenv("HARNESS_NOT_SET", raising=False)
    with pytest.raises(ValueError, match="HARNESS_NOT_SET"):
        expand_env("${HARNESS_NOT_SET}")


def test_the_repo_models_yaml_loads(monkeypatch):
    monkeypatch.delenv("HARNESS_AGENT_URL", raising=False)
    monkeypatch.delenv("HARNESS_LARGE_URL", raising=False)
    models = load_models()
    assert {"agent", "judge", "large"} <= set(models)
    assert models["agent"].model == models["judge"].model
