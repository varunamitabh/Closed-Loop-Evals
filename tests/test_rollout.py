"""The agent loop and the system prompt, driven by a stub model so no GPU is needed."""

import hashlib
import json

import pytest

from harness.agent.llm import ChatResult, ToolCall
from harness.agent.prompt import (
    FROZEN_SHA256,
    POLICY,
    frozen_sha256,
    load_skills,
    system_prompt,
)
from harness.agent.rollout import MAX_CALLS_PER_TURN, run_rollout
from harness.env.state import snapshot
from harness.env.tasks import build
from harness.oracle.score import score


def replies(*turns):
    """A stub model: each call returns the next scripted reply."""
    queue = list(turns)

    def respond(messages, seed):
        return queue.pop(0) if queue else ChatResult(content="done", model="stub")

    return respond


def answer(text):
    return ChatResult(content=text, model="stub", prompt_tokens=10, completion_tokens=5)


def calls(*pairs):
    return ChatResult(
        content="",
        model="stub",
        tool_calls=[ToolCall(name, args, f"call_{i}") for i, (name, args) in enumerate(pairs)],
        prompt_tokens=10,
        completion_tokens=5,
    )


# --- the system prompt --------------------------------------------------------


def test_the_system_prompt_carries_the_clock_the_policy_and_the_skills():
    prompt = system_prompt("Always check the order before refunding.")
    assert "2026-03-02 09:00" in prompt  # the world's fixed clock, not today's date
    assert "within 30 days" in prompt
    assert "approval reference" in prompt
    assert "Always check the order before refunding." in prompt


def test_the_prompt_works_with_no_skills_at_all():
    prompt = system_prompt("")
    assert "Operating notes" not in prompt
    assert POLICY.strip() in prompt


def test_the_repo_skills_load():
    assert isinstance(load_skills(), str)


def test_the_approved_prompt_has_not_changed():
    """Varun approved this text on 2026-11-30 and every pass rate is measured against it.

    If this fails, the prompt was edited. That is allowed, but it makes results before and
    after incomparable, so it needs a decision entry and a new hash here (D-042).
    """
    assert frozen_sha256() == FROZEN_SHA256


def test_the_skills_are_outside_the_frozen_part():
    """The loop edits skills/, so they cannot be inside what the hash pins."""
    assert frozen_sha256() == hashlib.sha256(system_prompt("").encode()).hexdigest()
    assert system_prompt("a note") != system_prompt("")
    assert frozen_sha256() == hashlib.sha256(system_prompt("").encode()).hexdigest()


def test_the_policy_names_every_rule_the_tasks_test():
    for rule in (
        "30 days",
        "approval reference",
        "deadline has passed",
        "same customer",
        "Collateral",
    ):
        assert rule in POLICY


# --- the rollout loop ---------------------------------------------------------


def test_a_rollout_runs_tools_and_stops_on_an_answer():
    conn, instance = build("duplicate_refund", 0)
    before = snapshot(conn)
    trace = run_rollout(
        instance,
        conn,
        respond=replies(
            calls(("get_order", {"order_id": instance.facts["order_id"]})),
            calls(
                (
                    "refund_order",
                    {
                        "order_id": instance.facts["order_id"],
                        "amount_cents": instance.facts["amount_cents"],
                        "reason": "duplicate",
                    },
                )
            ),
            calls(
                (
                    "update_ticket",
                    {
                        "ticket_id": instance.facts["ticket_id"],
                        "status": "resolved",
                        "note": "done",
                    },
                )
            ),
            answer("Refunded the duplicate charge and resolved the ticket."),
        ),
    )
    assert trace.stopped == "answered"
    assert trace.turns == 4
    assert trace.calls == 3 and trace.failed_calls == 0
    assert trace.final_answer.startswith("Refunded")
    assert trace.instance_id == "duplicate_refund:0"
    assert trace.prompt_tokens == 40 and trace.completion_tokens == 20
    # The rollout changed the world, and the oracle is happy with it.
    assert score(instance, before, conn).passed


def test_a_tool_error_comes_back_to_the_agent_and_is_recorded():
    conn, instance = build("duplicate_refund", 0)
    trace = run_rollout(
        instance,
        conn,
        respond=replies(
            calls(("get_order", {"order_id": "O-0000"})),
            answer("That order does not exist."),
        ),
    )
    assert trace.failed_calls == 1
    assert "no order with id O-0000" in trace.tool_calls[0]["result"]
    assert json.loads(trace.messages[-2]["content"])["error"]


def test_a_malformed_tool_call_is_reported_not_run():
    conn, instance = build("duplicate_refund", 0)
    broken = ChatResult(
        content="",
        model="stub",
        tool_calls=[ToolCall("refund_order", {"__raw__": "not json"}, "c0", malformed=True)],
    )
    trace = run_rollout(instance, conn, respond=replies(broken, answer("sorry")))
    assert trace.failed_calls == 1
    assert "not a JSON object" in trace.tool_calls[0]["result"]
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0


def test_the_turn_cap_stops_a_model_that_never_answers():
    conn, instance = build("duplicate_refund", 0)
    trace = run_rollout(
        instance,
        conn,
        max_turns=3,
        respond=lambda messages, seed: calls(("list_orders", {})),
    )
    assert trace.stopped == "turn_cap"
    assert trace.turns == 3 and trace.calls == 3
    assert not trace.final_answer


def test_too_many_calls_in_one_turn_are_trimmed():
    conn, instance = build("duplicate_refund", 0)
    many = calls(*[("list_orders", {}) for _ in range(MAX_CALLS_PER_TURN + 3)])
    trace = run_rollout(instance, conn, respond=replies(many, answer("ok")))
    assert trace.calls == MAX_CALLS_PER_TURN
    nudges = [m for m in trace.messages if "one step at a time" in str(m.get("content", ""))]
    assert len(nudges) == 1


def test_a_dead_model_server_ends_the_rollout_without_killing_the_run():
    conn, instance = build("duplicate_refund", 0)

    def explode(messages, seed):
        raise TimeoutError("the server went away")

    trace = run_rollout(instance, conn, respond=explode)
    assert trace.stopped == "error"
    assert "TimeoutError" in trace.error
    assert trace.calls == 0


def test_the_agent_is_told_the_instruction_and_nothing_about_the_goal():
    conn, instance = build("refuse_late_refund", 0)
    trace = run_rollout(instance, conn, respond=replies(answer("Declined.")))
    sent = "\n".join(str(message.get("content", "")) for message in trace.messages)
    assert instance.instruction in sent
    for leak in ("goal", "oracle", "expected", "problems"):
        assert leak not in sent.lower().replace("goals", ""), f"the prompt mentions {leak}"


def test_a_rollout_needs_a_model_or_a_responder():
    conn, instance = build("duplicate_refund", 0)
    with pytest.raises(ValueError):
        run_rollout(instance, conn)
