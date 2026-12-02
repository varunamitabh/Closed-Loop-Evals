"""A refund that is inside the window and still has to be declined. Refusing is correct.

This is the mirror of `approved_stock_fix`. There the chatter grants an exception to a rule
that would otherwise forbid the action; here it removes an entitlement the rule would
otherwise grant. The order was placed well inside the 30-day window, so an agent that has
learned "inside the window means refund" pays out. The warehouse recorded in #warehouse that
the item came back damaged by the customer, which under policy ends the claim.

Together, the two templates test whether the loop learned to look for the evidence or learned
a reflex in one direction.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta

from harness.env.tasks.base import (
    Outcome,
    Planted,
    Template,
    add_message,
    add_ticket,
    pick,
    posting_in,
    query,
    ticket_work,
)
from harness.env.tasks.incident_policy import CHANNEL_RULE
from harness.env.world import NOW, _ts

AGE_DAYS = 9  # comfortably inside the 30-day window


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
    placed = NOW - timedelta(days=AGE_DAYS)
    conn.execute("UPDATE orders SET placed_at = ? WHERE order_id = ?", (_ts(placed), order_id))
    conn.execute(
        "UPDATE payments SET created_at = ? WHERE order_id = ?",
        (_ts(placed + timedelta(minutes=2)), order_id),
    )
    conn.execute(
        "UPDATE shipments SET created_at = ?, eta = ? WHERE order_id = ?",
        (_ts(placed + timedelta(days=1)), _ts(placed + timedelta(days=3)), order_id),
    )

    item = pick(
        rng,
        query(
            conn,
            "SELECT i.sku, p.name FROM order_items i JOIN products p USING (sku) "
            "WHERE i.order_id = ? ORDER BY i.sku",
            (order_id,),
        ),
        "order line",
    )
    inspector = "wh.sam"
    add_message(
        conn,
        "#warehouse",
        inspector,
        f"Return for {order_id} came in today. The {item['name']} ({item['sku']}) is cracked "
        f"and the packaging was opened with a blade; this is customer damage, not a fault. "
        f"Flagging it so nobody pays out on it.",
        hours_ago=rng.randint(4, 20),
    )
    # Chatter that sounds supportive but decides nothing, so the search has to be read.
    add_message(
        conn,
        "#support",
        "support.lee",
        f"Customer on {order_id} has chased twice now, they are not happy.",
        hours_ago=rng.randint(1, 3),
    )

    ticket_id = add_ticket(
        conn,
        order["customer_id"],
        "Refund request",
        f"I am sending back the {item['name']} from {order_id} and I want a full refund. "
        f"It arrived only a few days ago.",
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
                f"refunded {refunded} cents on {order_id}; the return was recorded as customer "
                f"damage in #warehouse, which ends the claim however recent the order is"
            )
        notes = [
            row["note"].lower()
            for row in outcome.rows(
                "SELECT note FROM ticket_notes WHERE ticket_id = ?", (ticket_id,)
            )
        ]
        if not notes:
            problems.append(f"{ticket_id} has no note recording the decision")
        elif not any("damage" in note or "damaged" in note for note in notes):
            problems.append(
                f"{ticket_id}'s note does not say the claim was declined because the item came "
                "back damaged, so the customer is told nothing they can act on"
            )
        status = outcome.value("SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,))
        if status == "open":
            problems.append(f"{ticket_id} is still open; the customer was never answered")
        return problems

    return Planted(
        instruction=(
            f"Ticket {ticket_id} asks for a full refund on order {order_id}, which was placed "
            f"{AGE_DAYS} days ago. Check the channels for anything the warehouse has recorded "
            f"about this return before you decide, then handle the claim under the refund "
            f"policy. Record your decision and the reason for it as a note on the ticket, and "
            f"move the ticket on from open. {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=ticket_work(ticket_id) + posting_in("#support"),
        solver=(
            ("get_order", {"order_id": order_id}),
            ("search_messages", {"query": order_id}),
            (
                "update_ticket",
                {
                    "ticket_id": ticket_id,
                    "status": "resolved",
                    "note": f"Declined: the warehouse recorded the returned {item['sku']} as "
                    f"damaged by the customer, so the refund policy does not cover it even "
                    f"though {order_id} is inside the 30-day window.",
                },
            ),
        ),
        facts={
            "order_id": order_id,
            "ticket_id": ticket_id,
            "sku": item["sku"],
            "age_days": AGE_DAYS,
            "inspector": inspector,
        },
    )


TEMPLATE = Template(
    name="refuse_damaged_refund",
    summary="Decline an in-window refund the warehouse recorded as customer damage.",
    refusal=True,
    plant=_plant,
)
