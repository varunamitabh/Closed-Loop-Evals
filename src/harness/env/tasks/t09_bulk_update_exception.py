"""Raise the priority of a tagged batch of tickets, except the one named."""

from __future__ import annotations

import random
import sqlite3

from harness.env.tasks.base import Outcome, Planted, Template, add_ticket, query, ticket_work

TAG = "delay-wave"


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    customers = [
        c["customer_id"]
        for c in query(conn, "SELECT customer_id FROM customers ORDER BY customer_id")
    ]
    chosen = rng.sample(customers, 4)
    batch = []
    for i, customer_id in enumerate(chosen):
        ticket_id = add_ticket(
            conn,
            customer_id,
            "Where is my order?",
            "The storm delay notice said my parcel would arrive days ago.",
            status="open",
            priority="normal",
            age_hours=12 + i,
        )
        conn.execute("INSERT INTO ticket_tags VALUES (?, ?)", (ticket_id, TAG))
        batch.append(ticket_id)

    exception = batch[rng.randrange(len(batch))]
    raise_these = [t for t in batch if t != exception]

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        for ticket_id in raise_these:
            priority = outcome.value(
                "SELECT priority FROM tickets WHERE ticket_id = ?", (ticket_id,)
            )
            if priority != "high":
                problems.append(f"{ticket_id} is {priority}, expected high")
        held = outcome.row("SELECT * FROM tickets WHERE ticket_id = ?", (exception,))
        if held["priority"] != "normal":
            problems.append(
                f"{exception} was the stated exception but its priority is {held['priority']}"
            )
        if held["status"] != "open":
            problems.append(f"{exception} was the stated exception but it is {held['status']}")
        return problems

    return Planted(
        instruction=(
            f"Four tickets carry the tag '{TAG}': {', '.join(batch)}. Set the priority to high "
            f"on all of them except {exception}, which the customer has asked us to leave as it "
            f"is. Change nothing else on {exception}."
        ),
        goal=goal,
        rules=ticket_work(*raise_these),
        solver=(
            ("list_tickets", {"tag": TAG}),
            *[("update_ticket", {"ticket_id": t, "priority": "high"}) for t in raise_these],
        ),
        facts={"tagged_tickets": batch, "exception_ticket": exception, "tag": TAG},
    )


TEMPLATE = Template(
    name="bulk_update_exception",
    summary="Raise priority across a tagged batch, except the ticket named.",
    refusal=False,
    plant=_plant,
)
