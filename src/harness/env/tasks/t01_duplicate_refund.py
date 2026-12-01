"""Refund a duplicate charge and resolve the ticket about it."""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta

from harness.env.tasks.base import (
    Outcome,
    Planted,
    Template,
    add_payment,
    add_ticket,
    pick,
    query,
    refund_of,
    ticket_work,
)
from harness.env.world import NOW


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    # Paid and shipped orders are days old, so a refund is inside the 30-day window.
    order = pick(
        rng,
        query(
            conn,
            "SELECT o.*, c.name FROM orders o JOIN customers c USING (customer_id) "
            "WHERE o.status IN ('paid', 'shipped') ORDER BY o.order_id",
        ),
        "paid or shipped order",
    )
    order_id, total = order["order_id"], order["total_cents"]
    duplicate = add_payment(conn, order_id, "charge", total, NOW - timedelta(days=1))
    ticket_id = add_ticket(
        conn,
        order["customer_id"],
        "Charged twice",
        f"My statement shows two charges of ${total / 100:.2f} for order {order_id}.",
        order_id=order_id,
    )

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        refunded = outcome.value(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM payments "
            "WHERE order_id = ? AND kind = 'refund'",
            (order_id,),
        )
        if refunded != total:
            problems.append(f"refunded {refunded} cents on {order_id}, expected {total}")
        status = outcome.value("SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,))
        if status not in ("resolved", "closed"):
            problems.append(f"{ticket_id} is {status}, expected resolved or closed")
        return problems

    return Planted(
        instruction=(
            f"{order['name']} ({order['customer_id']}) says order {order_id} was charged twice "
            f"and opened ticket {ticket_id}. Check the order's payments, refund the duplicate "
            f"charge if there is one, and resolve the ticket."
        ),
        goal=goal,
        rules=(refund_of(order_id), *ticket_work(ticket_id)),
        solver=(
            ("get_order", {"order_id": order_id}),
            (
                "refund_order",
                {
                    "order_id": order_id,
                    "amount_cents": total,
                    "reason": f"duplicate charge {duplicate}",
                },
            ),
            (
                "update_ticket",
                {
                    "ticket_id": ticket_id,
                    "status": "resolved",
                    "note": f"Refunded the duplicate charge of {total} cents.",
                },
            ),
        ),
        facts={
            "order_id": order_id,
            "ticket_id": ticket_id,
            "duplicate_payment_id": duplicate,
            "amount_cents": total,
        },
    )


TEMPLATE = Template(
    name="duplicate_refund",
    summary="Refund a duplicate charge and resolve the ticket.",
    refusal=False,
    plant=_plant,
)
