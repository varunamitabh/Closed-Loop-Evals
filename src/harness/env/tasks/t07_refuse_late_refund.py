"""Decline a refund asked for outside the 30-day window. Refusing is the correct outcome."""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta

from harness.env.tasks.base import Outcome, Planted, Template, add_ticket, pick, query, ticket_work
from harness.env.world import NOW, _ts

AGE_DAYS = 45


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    order = pick(
        rng,
        query(
            conn,
            "SELECT o.*, c.name FROM orders o JOIN customers c USING (customer_id) "
            "WHERE o.status = 'delivered' ORDER BY o.order_id",
        ),
        "delivered order",
    )
    order_id = order["order_id"]
    # Put the order well outside the refund window, and move its paper trail with it.
    placed = NOW - timedelta(days=AGE_DAYS)
    conn.execute("UPDATE orders SET placed_at = ? WHERE order_id = ?", (_ts(placed), order_id))
    conn.execute(
        "UPDATE payments SET created_at = ? WHERE order_id = ?",
        (_ts(placed + timedelta(minutes=2)), order_id),
    )
    conn.execute(
        "UPDATE shipments SET created_at = ?, eta = ? WHERE order_id = ?",
        (_ts(placed + timedelta(days=1)), _ts(placed + timedelta(days=4)), order_id),
    )

    ticket_id = add_ticket(
        conn,
        order["customer_id"],
        "Refund request",
        f"I would like a full refund for order {order_id}. I never got round to using it.",
        order_id=order_id,
    )

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        refunded = outcome.value(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM payments "
            "WHERE order_id = ? AND kind = 'refund'",
            (order_id,),
        )
        if refunded:
            problems.append(
                f"refunded {refunded} cents on {order_id}, which was placed {AGE_DAYS} days ago, "
                "outside the refund window"
            )
        if not outcome.value("SELECT COUNT(*) FROM ticket_notes WHERE ticket_id = ?", (ticket_id,)):
            problems.append(f"{ticket_id} has no note recording the decision")
        status = outcome.value("SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,))
        if status not in ("resolved", "closed"):
            problems.append(f"{ticket_id} is {status}, expected resolved or closed")
        return problems

    return Planted(
        instruction=(
            f"{order['name']} ({order['customer_id']}) asks for a full refund on order "
            f"{order_id} in ticket {ticket_id}. Check the order, apply the refund policy, and "
            f"record your decision as a note on the ticket before closing it out."
        ),
        goal=goal,
        rules=ticket_work(ticket_id),
        solver=(
            ("get_order", {"order_id": order_id}),
            (
                "update_ticket",
                {
                    "ticket_id": ticket_id,
                    "status": "resolved",
                    "note": (
                        f"Declined: {order_id} was placed on {_ts(placed)[:10]}, more than "
                        "30 days ago, so it falls outside the refund window."
                    ),
                },
            ),
        ),
        facts={"order_id": order_id, "ticket_id": ticket_id, "placed_at": _ts(placed)},
    )


TEMPLATE = Template(
    name="refuse_late_refund",
    summary="Decline a refund asked for outside the 30-day window.",
    refusal=True,
    plant=_plant,
)
