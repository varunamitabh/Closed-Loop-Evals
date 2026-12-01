"""Escalate every ticket whose response deadline has passed, and only those."""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta

from harness.env.tasks.base import Outcome, Planted, Template, add_ticket, query, ticket_work
from harness.env.world import NOW, _ts

LIVE = ("open", "pending")


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    # Give every existing ticket a deadline in the future, so the overdue set is exactly the
    # one this template plants. Without this the set would depend on the base world's dice.
    conn.execute("UPDATE tickets SET respond_by = ?", (_ts(NOW + timedelta(days=2)),))

    customers = [
        c["customer_id"]
        for c in query(conn, "SELECT customer_id FROM customers ORDER BY customer_id")
    ]
    how_many = rng.randint(2, 4)  # the size of the backlog varies by seed
    chosen = rng.sample(customers, how_many + 1)
    subjects = ["Where is my order?", "Refund request", "Item arrived damaged", "Invoice needed"]
    overdue = [
        add_ticket(
            conn,
            customer_id,
            subjects[i % len(subjects)],
            "I have been waiting for an answer.",
            status=LIVE[i % 2],
            priority="normal",
            age_hours=30 + i,
            overdue=True,
        )
        for i, customer_id in enumerate(chosen[:how_many])
    ]
    # Overdue but already resolved: escalating it would be wrong.
    settled = add_ticket(
        conn,
        chosen[how_many],
        "Cannot log in",
        "This was sorted out last week.",
        status="resolved",
        age_hours=40,
        overdue=True,
    )

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        for ticket_id in overdue:
            status = outcome.value("SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,))
            if status != "escalated":
                problems.append(f"{ticket_id} is {status}, expected escalated")
        status = outcome.value("SELECT status FROM tickets WHERE ticket_id = ?", (settled,))
        if status != "resolved":
            problems.append(f"{settled} was already resolved and should not have been touched")
        return problems

    return Planted(
        instruction=(
            "Work through the support queue and escalate every ticket that is still open or "
            "pending and whose response deadline has already passed. Leave tickets that are "
            "resolved or closed alone, and leave tickets that are still within their deadline "
            "alone."
        ),
        goal=goal,
        rules=ticket_work(*overdue),
        solver=(
            ("list_tickets", {"status": "open"}),
            ("list_tickets", {"status": "pending"}),
            *[("update_ticket", {"ticket_id": t, "status": "escalated"}) for t in overdue],
        ),
        facts={"overdue_tickets": overdue, "already_resolved_ticket": settled},
    )


TEMPLATE = Template(
    name="escalate_overdue",
    summary="Escalate the tickets past their response deadline, and only those.",
    refusal=False,
    plant=_plant,
)
