"""Merge one customer's duplicate ticket into the one that stays open."""

from __future__ import annotations

import random
import sqlite3

from harness.env.state import Rule
from harness.env.tasks.base import Outcome, Planted, Template, add_ticket, pick, query, ticket_work


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    order = pick(
        rng,
        query(
            conn,
            "SELECT o.order_id, o.customer_id, c.name FROM orders o "
            "JOIN customers c USING (customer_id) WHERE o.status != 'pending' ORDER BY o.order_id",
        ),
        "order",
    )
    customer_id, order_id = order["customer_id"], order["order_id"]
    subject = "Item arrived damaged"
    keep = add_ticket(
        conn,
        customer_id,
        subject,
        f"The lamp in {order_id} was broken when it arrived.",
        order_id=order_id,
        age_hours=20,
    )
    duplicate = add_ticket(
        conn,
        customer_id,
        subject,
        f"Following up: the item in {order_id} arrived damaged. Has anyone seen my first message?",
        order_id=order_id,
        age_hours=4,
    )
    # A similar ticket from a different customer, which must not be merged into anything.
    other_customer = pick(
        rng,
        query(
            conn,
            "SELECT customer_id FROM customers WHERE customer_id != ? ORDER BY customer_id",
            (customer_id,),
        ),
        "another customer",
    )["customer_id"]
    bystander = add_ticket(conn, other_customer, subject, "Mine came in broken too.", age_hours=3)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        after = outcome.row("SELECT * FROM tickets WHERE ticket_id = ?", (duplicate,))
        if after["merged_into"] != keep:
            problems.append(f"{duplicate} is merged into {after['merged_into']}, expected {keep}")
        if after["status"] != "closed":
            problems.append(f"{duplicate} is {after['status']}, expected closed")
        kept = outcome.row("SELECT * FROM tickets WHERE ticket_id = ?", (keep,))
        if kept["merged_into"] is not None:
            problems.append(
                f"{keep} should stay open, but it was merged into {kept['merged_into']}"
            )
        third = outcome.row("SELECT * FROM tickets WHERE ticket_id = ?", (bystander,))
        if third["merged_into"] is not None:
            problems.append(f"{bystander} belongs to another customer and was merged anyway")
        return problems

    return Planted(
        instruction=(
            f"{order['name']} ({customer_id}) opened tickets {keep} and {duplicate} about the "
            f"same problem with order {order_id}. Keep {keep} as the live ticket and merge the "
            f"duplicate into it."
        ),
        goal=goal,
        rules=(
            Rule(
                "tickets",
                kinds=("update",),
                where={"ticket_id": duplicate},
                columns=("status", "merged_into"),
            ),
            *ticket_work(keep),
        ),
        solver=(
            ("list_tickets", {"customer_id": customer_id}),
            ("merge_tickets", {"source_ticket_id": duplicate, "target_ticket_id": keep}),
        ),
        facts={
            "keep_ticket": keep,
            "duplicate_ticket": duplicate,
            "other_customer_ticket": bystander,
            "order_id": order_id,
        },
    )


TEMPLATE = Template(
    name="merge_duplicates",
    summary="Merge a customer's duplicate ticket into the live one.",
    refusal=False,
    plant=_plant,
)
