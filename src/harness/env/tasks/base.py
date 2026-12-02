"""What a task template is, and the pieces every template needs.

A template is a kind of job: "refund a duplicate charge", "escalate the overdue tickets". An
instance is that job on one seeded world. `plant` edits a fresh world to set the scenario up
and returns everything the rest of the project needs:

- `instruction`: the only part the agent sees.
- `goal`: what has to be true afterwards, read by the hidden oracle (Phase 1.4).
- `rules`: the changes this job allows. Anything else is collateral damage.
- `solver`: the tool calls that do the job, used to prove the task is solvable and that the
  oracle accepts a correct run.
- `facts`: the ids the scenario used, for traces and for the verifiers (Phase 2).

Templates own their goals because the goal is part of the job's definition. The agent is
given `instruction` and nothing else; the hidden oracle is the only thing that calls `goal`.
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from harness.env.state import Rule, Snapshot, snapshot
from harness.env.world import NOW, _ts

ToolCall = tuple[str, dict[str, Any]]


@dataclass(frozen=True)
class Outcome:
    """One finished rollout, as the oracle sees it."""

    before: Snapshot
    after: Snapshot
    conn: sqlite3.Connection  # the world as the rollout left it

    def rows(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute(sql, params)]

    def row(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        found = self.rows(sql, params)
        return found[0] if found else None

    def value(self, sql: str, params: tuple = ()) -> Any:
        found = self.conn.execute(sql, params).fetchone()
        return found[0] if found else None


def audit_args(outcome: Outcome, tool: str) -> list[dict[str, Any]]:
    """The arguments of every call to `tool` the rollout made, from the audit log.

    Policy that leaves no trace in the data still leaves one here: whether a stock
    adjustment carried an approval reference, for instance.
    """
    return [
        json.loads(row["args_json"])
        for row in outcome.rows(
            "SELECT args_json FROM audit_log WHERE tool = ? ORDER BY audit_id", (tool,)
        )
    ]


@dataclass(frozen=True)
class Planted:
    """What `Template.plant` returns once the scenario is in place."""

    instruction: str
    goal: Callable[[Outcome], list[str]]
    rules: tuple[Rule, ...]
    solver: tuple[ToolCall, ...]
    facts: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Template:
    """A kind of task. `plant` sets one up on a fresh world."""

    name: str
    summary: str
    refusal: bool  # the correct outcome is to decline and say why
    plant: Callable[[sqlite3.Connection, random.Random], Planted]


@dataclass(frozen=True)
class Instance:
    """One template on one seed: the unit of every number this project reports."""

    template: str
    seed: int
    world_seed: int
    refusal: bool
    instruction: str
    goal: Callable[[Outcome], list[str]]
    rules: tuple[Rule, ...]
    solver: tuple[ToolCall, ...]
    facts: dict[str, Any]

    @property
    def instance_id(self) -> str:
        return f"{self.template}:{self.seed}"


# --- planting helpers ---------------------------------------------------------


def pick(rng: random.Random, rows: list[Any], what: str) -> Any:
    """One row, chosen deterministically. Raises if the world has none, which is a bug."""
    if not rows:
        raise LookupError(f"this world has no {what}")
    return rows[rng.randrange(len(rows))]


def query(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, params)]


def next_id(conn: sqlite3.Connection, table: str, column: str, prefix: str, base: int) -> str:
    numbers = [int(r[0].split("-")[1]) for r in conn.execute(f"SELECT {column} FROM {table}")]
    return f"{prefix}-{max(numbers, default=base) + 1}"


def add_ticket(
    conn: sqlite3.Connection,
    customer_id: str,
    subject: str,
    body: str,
    *,
    order_id: str | None = None,
    status: str = "open",
    priority: str = "normal",
    age_hours: int = 6,
    overdue: bool = False,
) -> str:
    """Plant a ticket. `overdue` puts its response deadline in the past."""
    ticket_id = next_id(conn, "tickets", "ticket_id", "T", 2000)
    created = NOW - timedelta(hours=age_hours)
    respond_by = NOW - timedelta(hours=1) if overdue else NOW + timedelta(hours=8)
    conn.execute(
        "INSERT INTO tickets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
        (
            ticket_id,
            customer_id,
            order_id,
            subject,
            body,
            status,
            priority,
            _ts(created),
            _ts(respond_by),
        ),
    )
    return ticket_id


def add_payment(conn: sqlite3.Connection, order_id: str, kind: str, cents: int, when) -> str:
    payment_id = next_id(conn, "payments", "payment_id", "P", 5000)
    conn.execute(
        "INSERT INTO payments VALUES (?, ?, ?, ?, ?)",
        (payment_id, order_id, kind, cents, _ts(when)),
    )
    return payment_id


def set_stock(conn: sqlite3.Connection, sku: str, warehouse_id: str, on_hand: int) -> None:
    conn.execute(
        "INSERT INTO inventory (sku, warehouse_id, on_hand) VALUES (?, ?, ?) "
        "ON CONFLICT (sku, warehouse_id) DO UPDATE SET on_hand = excluded.on_hand",
        (sku, warehouse_id, on_hand),
    )


def add_incident(
    conn: sqlite3.Connection,
    title: str,
    severity: str,
    *,
    status: str = "open",
    opened_hours_ago: int = 3,
    detected_hours_ago: int | None = None,
    owner: str = "ops.ana",
    root_cause: str | None = None,
    resolution: str | None = None,
) -> str:
    """Plant an incident that already exists, for tasks that continue someone else's work."""
    incident_id = next_id(conn, "incidents", "incident_id", "INC", 100)
    opened = NOW - timedelta(hours=opened_hours_ago)
    detected = NOW - timedelta(hours=detected_hours_ago) if detected_hours_ago else None
    closed = _ts(NOW) if status in ("resolved", "closed") else None
    conn.execute(
        "INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            incident_id,
            title,
            severity,
            status,
            _ts(opened),
            _ts(detected) if detected else None,
            root_cause,
            resolution,
            owner,
            closed,
        ),
    )
    return incident_id


def add_incident_event(
    conn: sqlite3.Connection,
    incident_id: str,
    kind: str,
    detail: str,
    *,
    hours_ago: int = 2,
    actor: str = "ops.ana",
) -> None:
    conn.execute(
        "INSERT INTO incident_events (incident_id, at, actor, kind, detail) VALUES (?, ?, ?, ?, ?)",
        (incident_id, _ts(NOW - timedelta(hours=hours_ago)), actor, kind, detail),
    )


def add_message(
    conn: sqlite3.Connection,
    channel: str,
    author: str,
    body: str,
    *,
    hours_ago: int = 2,
) -> str:
    """Plant a message. Evidence that lives only in chatter forces the agent to search it."""
    message_id = next_id(conn, "messages", "message_id", "M", 7000)
    conn.execute(
        "INSERT INTO messages VALUES (?, ?, ?, ?, ?, NULL)",
        (message_id, channel, _ts(NOW - timedelta(hours=hours_ago)), author, body),
    )
    return message_id


def existing_incidents(conn: sqlite3.Connection) -> tuple[str, ...]:
    """Every incident id already in the world. Call this before the agent runs.

    The agent's own incident gets an id nobody can know at planting time, so rules about it
    are written as "any incident except these" (D-057).
    """
    return tuple(r[0] for r in conn.execute("SELECT incident_id FROM incidents ORDER BY 1"))


def add_log(conn: sqlite3.Connection, service: str, level: str, message: str, when) -> str:
    log_id = next_id(conn, "system_logs", "log_id", "L", 9000)
    conn.execute(
        "INSERT INTO system_logs VALUES (?, ?, ?, ?, ?)",
        (log_id, _ts(when), service, level, message),
    )
    return log_id


# --- rule helpers -------------------------------------------------------------


def ticket_work(*ticket_ids: str) -> tuple[Rule, ...]:
    """Working a ticket: its status, priority and tags, and notes on it.

    A support agent recording what it did is never collateral damage, so every template that
    concerns a ticket allows this much on that ticket and no other.
    """
    rules: list[Rule] = []
    for ticket_id in ticket_ids:
        rules += [
            Rule(
                "tickets",
                kinds=("update",),
                where={"ticket_id": ticket_id},
                columns=("status", "priority"),
            ),
            Rule("ticket_tags", kinds=("insert",), where={"ticket_id": ticket_id}),
            Rule("ticket_notes", kinds=("insert",), where={"ticket_id": ticket_id}),
        ]
    return tuple(rules)


def incident_work(untouchable: tuple[str, ...]) -> tuple[Rule, ...]:
    """Declaring and documenting one incident of the agent's own.

    Opening an incident, writing its timeline and linking records to it are the work.
    Touching an incident that was already there is not, so `untouchable` fences the
    pre-existing ones off: pass what `existing_incidents` returned before the rollout.
    """
    return (
        Rule("incidents", kinds=("insert",)),
        Rule("incidents", kinds=("update",), excluding={"incident_id": untouchable}),
        Rule("incident_events", kinds=("insert",), excluding={"incident_id": untouchable}),
        Rule("incident_links", kinds=("insert",), excluding={"incident_id": untouchable}),
    )


def posting_in(*channels: str) -> tuple[Rule, ...]:
    """Posting in the channels this job concerns.

    Telling the wrong audience is collateral damage, not a near miss, so a post anywhere
    else is unpermitted and the oracle reports it as such.
    """
    return tuple(Rule("messages", kinds=("insert",), where={"channel": c}) for c in channels)


def refund_of(order_id: str) -> Rule:
    return Rule("payments", kinds=("insert",), where={"order_id": order_id, "kind": "refund"})


def stock_at(sku: str, warehouse_id: str) -> Rule:
    return Rule(
        "inventory",
        kinds=("insert", "update"),
        where={"sku": sku, "warehouse_id": warehouse_id},
        columns=("on_hand",),
    )


def shipment_of(order_id: str) -> tuple[Rule, ...]:
    """Creating a shipment for an order, and marking the order shipped once it is complete."""
    return (
        Rule("shipments", kinds=("insert",), where={"order_id": order_id}),
        Rule("shipment_items", kinds=("insert",)),
        Rule("orders", kinds=("update",), where={"order_id": order_id}, columns=("status",)),
    )


def taking_snapshot(conn: sqlite3.Connection) -> Snapshot:
    """The 'before' state, taken once the scenario is planted and before the agent runs."""
    return snapshot(conn)
