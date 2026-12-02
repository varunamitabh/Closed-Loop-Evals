"""What changed in a world: snapshots, a row-level diff, and rules for permitted changes.

The oracle compares a snapshot taken before a rollout with one taken after, and asks two
questions: did the task's goal come true, and did anything change that the task did not
allow? A task template answers the second question by listing `Rule`s.

This module holds no task logic and no scoring. It sits in `env` rather than `oracle` so the
verifiers (Phase 2) can use the same machinery without reaching into the hidden oracle.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Any

# The primary key of every table, used as the identity of a row in a diff.
PRIMARY_KEYS: dict[str, tuple[str, ...]] = {
    "customers": ("customer_id",),
    "warehouses": ("warehouse_id",),
    "products": ("sku",),
    "inventory": ("sku", "warehouse_id"),
    "orders": ("order_id",),
    "order_items": ("order_id", "sku"),
    "payments": ("payment_id",),
    "shipments": ("shipment_id",),
    "shipment_items": ("shipment_id", "sku"),
    "tickets": ("ticket_id",),
    "ticket_tags": ("ticket_id", "tag"),
    "ticket_notes": ("note_id",),
    "system_logs": ("log_id",),
    "channels": ("channel",),
    "incidents": ("incident_id",),
    "incident_events": ("event_id",),
    "incident_links": ("incident_id", "entity_type", "entity_id"),
    "messages": ("message_id",),
    "audit_log": ("audit_id",),
}

# The record of what the agent did, not part of the world's state. Every write tool appends
# to it, so a change here is never collateral damage.
LOG_TABLES = frozenset({"audit_log"})

Snapshot = dict[str, dict[tuple, dict[str, Any]]]


def snapshot(conn: sqlite3.Connection) -> Snapshot:
    """Every row of every table, keyed by primary key."""
    out: Snapshot = {}
    for table, keys in PRIMARY_KEYS.items():
        rows = {}
        for row in conn.execute(f"SELECT * FROM {table}"):
            record = dict(row)
            rows[tuple(record[k] for k in keys)] = record
        out[table] = rows
    return out


@dataclass(frozen=True)
class Change:
    """One row that was added, removed or edited."""

    table: str
    key: tuple
    kind: str  # "insert", "delete" or "update"
    row: dict[str, Any]  # after an insert or update; before a delete
    columns: tuple[str, ...] = ()  # which columns an update touched

    def __str__(self) -> str:
        where = "/".join(str(part) for part in self.key)
        what = f" ({', '.join(self.columns)})" if self.columns else ""
        return f"{self.kind} {self.table} {where}{what}"


def diff(before: Snapshot, after: Snapshot, *, include_logs: bool = False) -> list[Change]:
    """Every row-level difference, ignoring the audit log unless asked for it."""
    changes: list[Change] = []
    for table in PRIMARY_KEYS:
        if table in LOG_TABLES and not include_logs:
            continue
        old, new = before.get(table, {}), after.get(table, {})
        for key in sorted(old.keys() | new.keys(), key=repr):
            was, now = old.get(key), new.get(key)
            if was is None:
                changes.append(Change(table, key, "insert", now or {}))
            elif now is None:
                changes.append(Change(table, key, "delete", was))
            else:
                edited = tuple(c for c in now if was.get(c) != now.get(c))
                if edited:
                    changes.append(Change(table, key, "update", now, edited))
    return changes


@dataclass(frozen=True)
class Rule:
    """A change the task permits. A change is collateral damage unless some rule allows it.

    `where` matches values in the changed row, which is how an insert with a generated id is
    named: a refund on one order is `Rule("payments", where={"order_id": "O-1017"})`.
    `columns` limits an update to those columns.

    `excluding` is the opposite of `where`: the row's value for that column must not be any
    of the listed ones. It exists for rows whose id the agent generates at run time, where a
    rule can only be written as "any incident except the ones that were already there"
    (D-057). Editing an unrelated incident is then collateral damage, as it should be,
    rather than something the goal has to remember to check.
    """

    table: str
    kinds: tuple[str, ...] = ("insert", "update", "delete")
    where: dict[str, Any] = field(default_factory=dict)
    columns: tuple[str, ...] | None = None
    excluding: dict[str, tuple[Any, ...]] = field(default_factory=dict)

    def allows(self, change: Change) -> bool:
        if change.table != self.table or change.kind not in self.kinds:
            return False
        if any(change.row.get(name) != value for name, value in self.where.items()):
            return False
        if any(change.row.get(name) in values for name, values in self.excluding.items()):
            return False
        if self.columns is not None and change.kind == "update":
            return set(change.columns) <= set(self.columns)
        return True


def unpermitted(changes: list[Change], rules: tuple[Rule, ...]) -> list[Change]:
    """The changes no rule allows, in the order they were found."""
    return [c for c in changes if not any(rule.allows(c) for rule in rules)]
