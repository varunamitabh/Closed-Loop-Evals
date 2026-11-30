"""One chat() used by every component: agent, judge, proposer, red-teamer.

Messages use one neutral shape, whichever provider answers:

    {"role": "system" | "user", "content": str}
    {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "arguments": dict}]}
    {"role": "tool", "tool_call_id": str, "name": str, "content": str}

Every call is cached on disk under a key that includes the model revision, the full prompt,
the tools, the seed and the temperature. The same call twice returns the stored answer, so a
killed run resumes where it stopped and a finished run can be replayed without a model.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx

from harness.config import LOCAL_PROVIDERS, RUNS_DIR, ModelConfig, load_lock, load_models

CALL_LOG = RUNS_DIR / "llm_calls.jsonl"
RETRY_STATUS = {429, 500, 502, 503, 504}
_LOG_LOCK = threading.Lock()  # rollouts may run in parallel threads (D-036)
_HF_COMMIT = re.compile(r"[0-9a-f]{40}")


class ModelNotAvailable(RuntimeError):
    """The model is not pulled, or the server is not running."""


class PinMismatch(RuntimeError):
    """The local model file differs from the digest recorded in models.lock.json."""


class MissingKey(RuntimeError):
    """The hosted provider's API key is not set."""


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]
    id: str = ""
    malformed: bool = False  # the model's arguments were not a JSON object


@dataclass
class ChatResult:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_s: float = 0.0
    model: str = ""
    revision: str = ""  # Ollama: file digest; vLLM: Hugging Face commit; hosted: model id
    cached: bool = False
    timings: dict[str, float] = field(default_factory=dict)  # Ollama's own breakdown, seconds


def assistant_message(result: ChatResult) -> dict[str, Any]:
    """The message to append to the history after a model turn."""
    msg: dict[str, Any] = {"role": "assistant", "content": result.content}
    if result.tool_calls:
        msg["tool_calls"] = [
            {"id": c.id, "name": c.name, "arguments": c.arguments} for c in result.tool_calls
        ]
    return msg


def tool_message(call: ToolCall, content: str) -> dict[str, Any]:
    """The message that returns a tool's output to the model."""
    return {"role": "tool", "tool_call_id": call.id, "name": call.name, "content": content}


# --- revision and cache key -------------------------------------------------

_DIGESTS: dict[tuple[str, str], str] = {}


def ollama_digest(cfg: ModelConfig, client: httpx.Client) -> str:
    """The digest of the pulled model file, read once per process."""
    slot = (cfg.base_url, cfg.model)
    if slot not in _DIGESTS:
        try:
            resp = client.get(f"{cfg.base_url}/api/tags")
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ModelNotAvailable(
                f"Ollama is not reachable at {cfg.base_url}. Open the Ollama app, then retry."
            ) from exc
        names = {cfg.model, f"{cfg.model}:latest"}
        for entry in resp.json().get("models", []):
            if entry.get("name") in names or entry.get("model") in names:
                _DIGESTS[slot] = entry["digest"]
                break
        else:
            raise ModelNotAvailable(f"Model {cfg.model!r} is not pulled. Run: make pull")
    return _DIGESTS[slot]


def vllm_revision(cfg: ModelConfig, client: httpx.Client) -> str:
    """The Hugging Face commit a vLLM server is serving, read once per process.

    scripts/hpc/vllm_up.sh serves the model from its snapshot folder, whose name is the
    commit hash, so the server's `root` names the exact weights (D-037).
    """
    slot = (cfg.base_url, cfg.model)
    if slot not in _DIGESTS:
        try:
            resp = client.get(f"{cfg.base_url}/models")
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ModelNotAvailable(
                f"vLLM is not reachable at {cfg.base_url}. On the GPU node run "
                "`source scripts/hpc/vllm_up.sh`, then retry."
            ) from exc
        for entry in resp.json().get("data", []):
            if entry.get("id") == cfg.model:
                root = str(entry.get("root") or "")
                name = Path(root).name
                _DIGESTS[slot] = name if _HF_COMMIT.fullmatch(name) else root
                break
        else:
            raise ModelNotAvailable(
                f"The server at {cfg.base_url} does not serve {cfg.model!r}. "
                "Check models.yaml and restart it with scripts/hpc/vllm_up.sh."
            )
    return _DIGESTS[slot]


def local_revision(cfg: ModelConfig, client: httpx.Client) -> str:
    """Ollama's file digest or vLLM's Hugging Face commit."""
    return ollama_digest(cfg, client) if cfg.provider == "ollama" else vllm_revision(cfg, client)


def pinned_revision(cfg: ModelConfig, lock: dict[str, Any]) -> str | None:
    entry = lock.get(cfg.model, {})
    return entry.get("revision") or entry.get("digest")


def model_revision(cfg: ModelConfig, client: httpx.Client, lock: dict[str, Any]) -> str:
    """What identifies the exact model. Refuses to run if a pinned model has changed."""
    if cfg.provider not in LOCAL_PROVIDERS:
        return cfg.model
    revision = local_revision(cfg, client)
    pinned = pinned_revision(cfg, lock)
    if pinned and pinned != revision:
        raise PinMismatch(
            f"{cfg.model} is at {revision[:12]} but models.lock.json pins {pinned[:12]}. "
            "Results would not be comparable. Run `make pin` only if the change is intended, "
            "and record it in DECISIONS.md."
        )
    return revision


def cache_key(
    cfg: ModelConfig,
    revision: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    temperature: float,
    seed: int,
    max_tokens: int | None,
) -> str:
    payload = {
        "v": 1,
        "provider": cfg.provider,
        "model": cfg.model,
        "revision": revision,
        "messages": messages,
        "tools": tools or [],
        "temperature": temperature,
        "seed": seed,
        "max_tokens": max_tokens,
        "num_ctx": cfg.num_ctx,
        "think": cfg.think,
        "extra_body": cfg.extra_body,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


# --- providers --------------------------------------------------------------


def _parse_arguments(raw: Any) -> tuple[dict[str, Any], bool]:
    if isinstance(raw, dict):
        return raw, False
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {"__raw__": raw}, True
    return (parsed, False) if isinstance(parsed, dict) else ({"__raw__": raw}, True)


def _to_ollama(msg: dict[str, Any]) -> dict[str, Any]:
    if msg["role"] == "assistant" and msg.get("tool_calls"):
        calls = [
            {"function": {"name": c["name"], "arguments": c["arguments"]}}
            for c in msg["tool_calls"]
        ]
        return {"role": "assistant", "content": msg.get("content", ""), "tool_calls": calls}
    if msg["role"] == "tool":
        return {"role": "tool", "content": msg["content"], "tool_name": msg.get("name", "")}
    return {"role": msg["role"], "content": msg.get("content", "")}


def _call_ollama(cfg, client, messages, tools, temperature, seed, max_tokens) -> ChatResult:
    options: dict[str, Any] = {"temperature": temperature, "seed": seed}
    if cfg.num_ctx:
        options["num_ctx"] = cfg.num_ctx
    if max_tokens:
        options["num_predict"] = max_tokens
    body: dict[str, Any] = {
        "model": cfg.model,
        "messages": [_to_ollama(m) for m in messages],
        "stream": False,
        "options": options,
    }
    if tools:
        body["tools"] = tools
    if cfg.think is not None:
        body["think"] = cfg.think
    if cfg.keep_alive:
        body["keep_alive"] = cfg.keep_alive

    resp = client.post(f"{cfg.base_url}/api/chat", json=body, timeout=cfg.timeout_s)
    if resp.status_code >= 400:
        raise RuntimeError(f"Ollama returned {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    msg = data.get("message", {})
    calls = []
    for i, raw in enumerate(msg.get("tool_calls") or []):
        fn = raw.get("function", {})
        args, bad = _parse_arguments(fn.get("arguments", {}))
        calls.append(ToolCall(fn.get("name", ""), args, raw.get("id") or f"call_{i}", bad))
    ns = 1e9
    return ChatResult(
        content=msg.get("content") or "",
        tool_calls=calls,
        prompt_tokens=data.get("prompt_eval_count"),
        completion_tokens=data.get("eval_count"),
        model=data.get("model", cfg.model),
        timings={
            "load_s": data.get("load_duration", 0) / ns,
            "prompt_s": data.get("prompt_eval_duration", 0) / ns,
            "generate_s": data.get("eval_duration", 0) / ns,
        },
    )


def _to_openai(msg: dict[str, Any]) -> dict[str, Any]:
    if msg["role"] == "assistant" and msg.get("tool_calls"):
        calls = [
            {
                "id": c["id"],
                "type": "function",
                "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])},
            }
            for c in msg["tool_calls"]
        ]
        return {"role": "assistant", "content": msg.get("content") or None, "tool_calls": calls}
    if msg["role"] == "tool":
        return {"role": "tool", "tool_call_id": msg["tool_call_id"], "content": msg["content"]}
    return {"role": msg["role"], "content": msg.get("content", "")}


def _call_openai(cfg, client, messages, tools, temperature, seed, max_tokens) -> ChatResult:
    """Any OpenAI-compatible server: a hosted provider, or a local vLLM with no key."""
    headers = {}
    if cfg.api_key_env:
        key = cfg.api_key()
        if not key:
            raise MissingKey(
                f"{cfg.api_key_env} is not set. Copy .env.example to .env and put the key there."
            )
        headers["Authorization"] = f"Bearer {key}"
    body: dict[str, Any] = {
        "model": cfg.model,
        "messages": [_to_openai(m) for m in messages],
        "temperature": temperature,
        "seed": seed,
        **(cfg.extra_body or {}),
    }
    if max_tokens:
        body["max_tokens"] = max_tokens
    if tools:
        body["tools"] = tools

    for attempt in range(5):
        resp = client.post(
            f"{cfg.base_url}/chat/completions",
            json=body,
            headers=headers,
            timeout=cfg.timeout_s,
        )
        if resp.status_code in RETRY_STATUS and attempt < 4:
            try:
                wait = float(resp.headers.get("retry-after", 2**attempt))
            except ValueError:
                wait = 2**attempt
            time.sleep(min(wait, 60))
            continue
        break
    if resp.status_code >= 400:
        raise RuntimeError(f"{cfg.base_url} returned {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    msg = data["choices"][0]["message"]
    calls = []
    for i, raw in enumerate(msg.get("tool_calls") or []):
        fn = raw.get("function", {})
        args, bad = _parse_arguments(fn.get("arguments", "{}"))
        calls.append(ToolCall(fn.get("name", ""), args, raw.get("id") or f"call_{i}", bad))
    usage = data.get("usage") or {}
    return ChatResult(
        content=msg.get("content") or "",
        tool_calls=calls,
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        model=data.get("model", cfg.model),
    )


_PROVIDERS = {"ollama": _call_ollama, "openai": _call_openai, "vllm": _call_openai}


# --- the one entry point ----------------------------------------------------


def _result_from_json(data: dict[str, Any]) -> ChatResult:
    calls = [ToolCall(**c) for c in data.pop("tool_calls", [])]
    return ChatResult(tool_calls=calls, **data)


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(text)
    tmp.replace(path)


def chat(
    role: str | ModelConfig,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    *,
    seed: int = 0,
    temperature: float | None = None,
    max_tokens: int | None = None,
    use_cache: bool = True,
    client: httpx.Client | None = None,
    lock: dict[str, Any] | None = None,
    log_path: Path | None = CALL_LOG,
) -> ChatResult:
    """Send one chat turn to the model configured for `role` in models.yaml.

    `seed` separates rollouts: the same seed replays the stored answer, a new seed samples
    a new one. Pass `use_cache=False` to measure real latency.
    """
    cfg = role if isinstance(role, ModelConfig) else load_models()[role]
    if cfg.provider not in _PROVIDERS:
        raise ValueError(f"Unknown provider {cfg.provider!r} for role {cfg.role!r}")
    temp = cfg.temperature if temperature is None else temperature
    limit = cfg.max_tokens if max_tokens is None else max_tokens
    owns_client = client is None
    client = client or httpx.Client(timeout=cfg.timeout_s)
    try:
        revision = model_revision(cfg, client, load_lock() if lock is None else lock)
        key = cache_key(cfg, revision, messages, tools, temp, seed, limit)
        path = cfg.cache_path / key[:2] / f"{key}.json"
        if use_cache and path.exists():
            result = _result_from_json(json.loads(path.read_text()))
            result.cached = True
        else:
            start = time.perf_counter()
            result = _PROVIDERS[cfg.provider](cfg, client, messages, tools, temp, seed, limit)
            result.latency_s = round(time.perf_counter() - start, 4)
            result.revision = revision
            if use_cache:
                _write_atomic(path, json.dumps(asdict(result), ensure_ascii=False))
    finally:
        if owns_client:
            client.close()

    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "ts": round(time.time(), 3),
            "role": cfg.role,
            "model": cfg.model,
            "revision": result.revision,
            "seed": seed,
            "temperature": temp,
            "key": key,
            "cached": result.cached,
            "latency_s": result.latency_s,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "tool_calls": len(result.tool_calls),
        }
        with _LOG_LOCK, log_path.open("a") as fh:
            fh.write(json.dumps(record) + "\n")
    return result
