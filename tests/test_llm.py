"""The model adapter, tested against a fake server so no model or network is needed."""

import json

import httpx
import pytest

from harness.agent import llm
from harness.agent.llm import (
    MissingKey,
    ModelNotAvailable,
    PinMismatch,
    assistant_message,
    chat,
    tool_message,
)
from harness.config import ModelConfig

USER = [{"role": "user", "content": "Pull up order O-1001."}]
TOOLS = [{"type": "function", "function": {"name": "get_order", "parameters": {}}}]


@pytest.fixture(autouse=True)
def _forget_digests():
    llm._DIGESTS.clear()


def ollama_cfg(tmp_path) -> ModelConfig:
    return ModelConfig(
        role="agent",
        provider="ollama",
        base_url="http://ollama.test",
        model="tiny:1b",
        temperature=0.5,
        num_ctx=2048,
        think=False,
        cache_dir=str(tmp_path / "cache"),
    )


def ollama_client(seen: list, digest: str = "sha-aaa", pulled: str = "tiny:1b") -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": pulled, "digest": digest}]})
        seen.append(json.loads(request.content))
        reply = {
            "model": "tiny:1b",
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"function": {"name": "get_order", "arguments": {"order_id": "O-1001"}}}
                ],
            },
            "prompt_eval_count": 50,
            "eval_count": 12,
            "prompt_eval_duration": 2_000_000_000,
            "eval_duration": 1_000_000_000,
        }
        return httpx.Response(200, json=reply)

    return httpx.Client(transport=httpx.MockTransport(handler))


def run(cfg, client, tmp_path, **kwargs):
    kwargs.setdefault("lock", {})
    return chat(cfg, USER, TOOLS, client=client, log_path=tmp_path / "calls.jsonl", **kwargs)


def test_same_call_twice_hits_the_cache(tmp_path):
    seen: list = []
    cfg, client = ollama_cfg(tmp_path), ollama_client(seen)
    first = run(cfg, client, tmp_path, seed=3)
    second = run(cfg, client, tmp_path, seed=3)
    assert len(seen) == 1
    assert not first.cached and second.cached
    assert second.tool_calls[0].arguments == {"order_id": "O-1001"}
    assert second.revision == "sha-aaa"


def test_a_new_seed_or_temperature_is_a_new_call(tmp_path):
    seen: list = []
    cfg, client = ollama_cfg(tmp_path), ollama_client(seen)
    run(cfg, client, tmp_path, seed=1)
    run(cfg, client, tmp_path, seed=2)
    run(cfg, client, tmp_path, seed=2, temperature=0.0)
    assert len(seen) == 3


def test_cache_can_be_bypassed(tmp_path):
    seen: list = []
    cfg, client = ollama_cfg(tmp_path), ollama_client(seen)
    run(cfg, client, tmp_path, use_cache=False)
    run(cfg, client, tmp_path, use_cache=False)
    assert len(seen) == 2


def test_request_carries_the_sampling_settings(tmp_path):
    seen: list = []
    run(ollama_cfg(tmp_path), ollama_client(seen), tmp_path, seed=7)
    body = seen[0]
    assert body["options"] == {"temperature": 0.5, "seed": 7, "num_ctx": 2048}
    assert body["think"] is False and body["stream"] is False
    assert body["tools"] == TOOLS


def test_ollama_timings_and_tokens_are_reported(tmp_path):
    result = run(ollama_cfg(tmp_path), ollama_client([]), tmp_path)
    assert (result.prompt_tokens, result.completion_tokens) == (50, 12)
    assert result.timings["prompt_s"] == 2.0 and result.timings["generate_s"] == 1.0


def test_a_changed_model_file_is_refused(tmp_path):
    cfg, client = ollama_cfg(tmp_path), ollama_client([], digest="sha-new")
    with pytest.raises(PinMismatch):
        run(cfg, client, tmp_path, lock={"tiny:1b": {"digest": "sha-old"}})
    assert run(cfg, client, tmp_path, lock={"tiny:1b": {"digest": "sha-new"}}).tool_calls


def test_a_model_that_is_not_pulled_is_reported(tmp_path):
    with pytest.raises(ModelNotAvailable, match="make pull"):
        run(ollama_cfg(tmp_path), ollama_client([], pulled="other:7b"), tmp_path)


def test_history_round_trips_to_ollama(tmp_path):
    seen: list = []
    cfg, client = ollama_cfg(tmp_path), ollama_client(seen)
    first = run(cfg, client, tmp_path)
    history = USER + [assistant_message(first), tool_message(first.tool_calls[0], '{"ok": 1}')]
    chat(cfg, history, TOOLS, client=client, lock={}, log_path=None)
    sent = seen[1]["messages"]
    assert sent[1]["tool_calls"] == [
        {"function": {"name": "get_order", "arguments": {"order_id": "O-1001"}}}
    ]
    assert sent[2] == {"role": "tool", "content": '{"ok": 1}', "tool_name": "get_order"}


def test_call_log_records_the_call_without_its_content(tmp_path):
    run(ollama_cfg(tmp_path), ollama_client([]), tmp_path, seed=5)
    record = json.loads((tmp_path / "calls.jsonl").read_text())
    assert record["seed"] == 5 and record["revision"] == "sha-aaa" and record["tool_calls"] == 1
    assert "messages" not in record


# --- hosted, OpenAI-compatible provider ---------------------------------------


def hosted_cfg(tmp_path) -> ModelConfig:
    return ModelConfig(
        role="large",
        provider="openai",
        base_url="http://hosted.test/v1",
        model="big-model",
        api_key_env="HARNESS_TEST_ONLY_KEY",
        cache_dir=str(tmp_path / "cache"),
    )


def hosted_client(seen: list, arguments: str, fail_first: int = 0) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) <= fail_first:
            return httpx.Response(429, headers={"retry-after": "0"}, json={})
        call = {"id": "call_x", "function": {"name": "get_order", "arguments": arguments}}
        reply = {
            "model": "big-model",
            "choices": [{"message": {"content": None, "tool_calls": [call]}}],
            "usage": {"prompt_tokens": 40, "completion_tokens": 9},
        }
        return httpx.Response(200, json=reply)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_hosted_call_parses_arguments_and_sends_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_TEST_ONLY_KEY", "test-key")
    seen: list = []
    result = run(hosted_cfg(tmp_path), hosted_client(seen, '{"order_id": "O-1001"}'), tmp_path)
    assert result.tool_calls[0].arguments == {"order_id": "O-1001"}
    assert not result.tool_calls[0].malformed
    assert seen[0].headers["authorization"] == "Bearer test-key"
    assert result.revision == "big-model"


def test_hosted_arguments_that_are_not_json_are_flagged(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_TEST_ONLY_KEY", "test-key")
    result = run(hosted_cfg(tmp_path), hosted_client([], "{order_id: O-1001"), tmp_path)
    assert result.tool_calls[0].malformed


def test_hosted_rate_limit_is_retried(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_TEST_ONLY_KEY", "test-key")
    seen: list = []
    result = run(hosted_cfg(tmp_path), hosted_client(seen, "{}", fail_first=2), tmp_path)
    assert len(seen) == 3 and result.tool_calls


def test_hosted_call_without_a_key_explains_the_fix(tmp_path, monkeypatch):
    monkeypatch.delenv("HARNESS_TEST_ONLY_KEY", raising=False)
    with pytest.raises(MissingKey, match=".env"):
        run(hosted_cfg(tmp_path), hosted_client([], "{}"), tmp_path)


# --- local vLLM server (OpenAI-compatible, no key) ----------------------------

COMMIT = "0123456789abcdef0123456789abcdef01234567"


def vllm_cfg(tmp_path) -> ModelConfig:
    return ModelConfig(
        role="agent",
        provider="vllm",
        base_url="http://vllm.test/v1",
        model="Org/Model-8B",
        temperature=0.7,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}, "top_k": 20},
        cache_dir=str(tmp_path / "cache"),
    )


def vllm_client(seen: list, served: str = "Org/Model-8B", commit: str = COMMIT) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            root = f"/orange/hf/hub/models--Org--Model-8B/snapshots/{commit}"
            return httpx.Response(200, json={"data": [{"id": served, "root": root}]})
        seen.append(request)
        call = {
            "id": "call_1",
            "function": {"name": "get_order", "arguments": '{"order_id": "O-1"}'},
        }
        reply = {
            "model": served,
            "choices": [{"message": {"content": "", "tool_calls": [call]}}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 8},
        }
        return httpx.Response(200, json=reply)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_vllm_call_needs_no_key_and_sends_extra_fields(tmp_path):
    seen: list = []
    result = run(vllm_cfg(tmp_path), vllm_client(seen), tmp_path, seed=4)
    assert "authorization" not in seen[0].headers
    body = json.loads(seen[0].content)
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["top_k"] == 20 and body["seed"] == 4 and body["temperature"] == 0.7
    assert result.tool_calls[0].arguments == {"order_id": "O-1"}


def test_vllm_revision_is_the_served_commit(tmp_path):
    result = run(vllm_cfg(tmp_path), vllm_client([]), tmp_path)
    assert result.revision == COMMIT


def test_vllm_changed_commit_is_refused(tmp_path):
    cfg, client = vllm_cfg(tmp_path), vllm_client([], commit="f" * 40)
    with pytest.raises(PinMismatch):
        run(cfg, client, tmp_path, lock={"Org/Model-8B": {"revision": COMMIT}})


def test_vllm_serving_another_model_is_reported(tmp_path):
    with pytest.raises(ModelNotAvailable, match="does not serve"):
        run(vllm_cfg(tmp_path), vllm_client([], served="Other/Model"), tmp_path)


def test_extra_fields_are_part_of_the_cache_key(tmp_path):
    seen: list = []
    client = vllm_client(seen)
    run(vllm_cfg(tmp_path), client, tmp_path)
    other = ModelConfig(**{**vllm_cfg(tmp_path).__dict__, "extra_body": {"top_k": 5}})
    run(other, client, tmp_path)
    assert len(seen) == 2
