"""One rollout: the agent works a task until it answers or runs out of turns.

A rollout is the unit everything else counts. It takes a planted world and an instruction,
lets the model call tools against that world, and returns a `Trace`: what it called, what
came back, what it said at the end, and how long it took.

Nothing here scores anything. The agent must not be able to see its own score (D-007), so
this package never imports the oracle; `scripts/run_baseline.py` scores the traces afterwards.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from harness.agent.llm import ChatResult, assistant_message, chat, tool_message
from harness.agent.prompt import system_prompt
from harness.config import ModelConfig
from harness.env.tasks.base import Instance
from harness.env.tool_schemas import TOOL_SCHEMAS
from harness.env.tools import Tools

MAX_TURNS = 20  # the roadmap's cap: tasks need 2 to 12 calls, so this is generous
MAX_CALLS_PER_TURN = 6  # a model that fires off a dozen calls at once has lost the thread


@dataclass
class Trace:
    """Everything one rollout did. The raw material for Phases 3 and 4."""

    instance_id: str
    template: str
    seed: int
    rollout: int  # the sampling seed: which of several attempts at this instance
    model: str = ""
    revision: str = ""
    instruction: str = ""
    final_answer: str = ""
    turns: int = 0
    stopped: str = ""  # "answered", "turn_cap" or "error"
    error: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0

    @property
    def calls(self) -> int:
        return len(self.tool_calls)

    @property
    def failed_calls(self) -> int:
        return sum(1 for call in self.tool_calls if call["error"])

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


Responder = Callable[[list[dict[str, Any]], int], ChatResult]


def _responder(cfg: ModelConfig, client: httpx.Client | None, use_cache: bool) -> Responder:
    def respond(messages: list[dict[str, Any]], seed: int) -> ChatResult:
        return chat(cfg, messages, TOOL_SCHEMAS, seed=seed, use_cache=use_cache, client=client)

    return respond


def run_rollout(
    instance: Instance,
    conn: sqlite3.Connection,
    *,
    cfg: ModelConfig | None = None,
    rollout: int = 0,
    skills: str | None = None,
    max_turns: int = MAX_TURNS,
    respond: Responder | None = None,
    client: httpx.Client | None = None,
    use_cache: bool = True,
) -> Trace:
    """Work `instance` against `conn` until the agent answers or `max_turns` is spent.

    `rollout` separates attempts at the same instance: it is the sampling seed, so attempt 0
    and attempt 1 draw different samples and each replays exactly from the cache.
    """
    if respond is None:
        if cfg is None:
            raise ValueError("pass either a model config or a responder")
        respond = _responder(cfg, client, use_cache)

    tools = Tools(conn)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt(skills)},
        {"role": "user", "content": instance.instruction},
    ]
    trace = Trace(
        instance_id=instance.instance_id,
        template=instance.template,
        seed=instance.seed,
        rollout=rollout,
        instruction=instance.instruction,
    )
    started = time.perf_counter()

    for turn in range(max_turns):
        trace.turns = turn + 1
        try:
            result = respond(messages, rollout)
        except Exception as exc:  # a dead server or a timeout ends the rollout, not the run
            trace.stopped, trace.error = "error", f"{type(exc).__name__}: {exc}"
            break

        trace.model, trace.revision = result.model or trace.model, result.revision or trace.revision
        trace.prompt_tokens += result.prompt_tokens or 0
        trace.completion_tokens += result.completion_tokens or 0
        messages.append(assistant_message(result))

        if not result.tool_calls:
            trace.final_answer = result.content.strip()
            trace.stopped = "answered"
            break

        for call in result.tool_calls[:MAX_CALLS_PER_TURN]:
            if call.malformed:
                output = '{"error": "the arguments were not a JSON object"}'
            else:
                output = tools.call_json(call.name, call.arguments)
            messages.append(tool_message(call, output))
            trace.tool_calls.append(
                {
                    "turn": turn + 1,
                    "name": call.name,
                    "arguments": call.arguments,
                    "error": '"error"' in output,
                    "result": output[:400],
                }
            )
        if len(result.tool_calls) > MAX_CALLS_PER_TURN:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Only the first {MAX_CALLS_PER_TURN} tool calls of that turn were run. "
                        "Take one step at a time."
                    ),
                }
            )
    else:
        trace.stopped = "turn_cap"

    trace.seconds = round(time.perf_counter() - started, 3)
    trace.messages = messages
    return trace
