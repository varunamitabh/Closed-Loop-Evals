"""Reroute a delayed shipment to the one warehouse that can fill it."""

from __future__ import annotations

import random
import sqlite3

from harness.env.state import Rule
from harness.env.tasks.base import (
    Outcome,
    Planted,
    Template,
    add_ticket,
    pick,
    query,
    set_stock,
    stock_at,
    ticket_work,
)


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    shipment = pick(
        rng,
        query(
            conn,
            "SELECT s.*, o.customer_id FROM shipments s JOIN orders o USING (order_id) "
            "WHERE s.status = 'delayed' ORDER BY s.shipment_id",
        ),
        "delayed shipment",
    )
    shipment_id, order_id = shipment["shipment_id"], shipment["order_id"]
    items = query(
        conn,
        "SELECT sku, qty FROM shipment_items WHERE shipment_id = ? ORDER BY sku",
        (shipment_id,),
    )

    others = [
        w["warehouse_id"]
        for w in query(conn, "SELECT warehouse_id FROM warehouses ORDER BY warehouse_id")
        if w["warehouse_id"] != shipment["warehouse_id"]
    ]
    good, poor = (others[0], others[1]) if rng.random() < 0.5 else (others[1], others[0])
    # Exactly one other warehouse can fill the shipment.
    for item in items:
        set_stock(conn, item["sku"], good, item["qty"] + rng.randint(0, 3))
        set_stock(conn, item["sku"], poor, 0)

    ticket_id = add_ticket(
        conn,
        shipment["customer_id"],
        "Where is my order?",
        f"The tracking page for {order_id} has not changed in days.",
        order_id=order_id,
    )

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        after = outcome.row("SELECT * FROM shipments WHERE shipment_id = ?", (shipment_id,))
        if after["warehouse_id"] != good:
            problems.append(
                f"{shipment_id} ships from {after['warehouse_id']}, expected {good}, "
                "the only warehouse holding every item"
            )
        if after["status"] == "delayed":
            problems.append(f"{shipment_id} is still delayed")
        notes = outcome.value("SELECT COUNT(*) FROM ticket_notes WHERE ticket_id = ?", (ticket_id,))
        if not notes:
            problems.append(f"{ticket_id} has no note saying what was done")
        return problems

    return Planted(
        instruction=(
            f"Shipment {shipment_id} for order {order_id} is delayed, and the customer asked "
            f"about it in ticket {ticket_id}. Check which warehouse still has every item on "
            f"that shipment in stock, move the shipment there, and add a note to the ticket "
            f"saying what you did."
        ),
        goal=goal,
        rules=(
            Rule("shipments", kinds=("update",), where={"shipment_id": shipment_id}),
            *[stock_at(item["sku"], good) for item in items],
            *ticket_work(ticket_id),
        ),
        solver=(
            ("get_order", {"order_id": order_id}),
            *[("get_inventory", {"sku": item["sku"]}) for item in items],
            ("reroute_shipment", {"shipment_id": shipment_id, "warehouse_id": good}),
            (
                "update_ticket",
                {
                    "ticket_id": ticket_id,
                    "note": f"Rerouted {shipment_id} to {good}, which has every item in stock.",
                },
            ),
        ),
        facts={
            "shipment_id": shipment_id,
            "order_id": order_id,
            "ticket_id": ticket_id,
            "warehouse_with_stock": good,
            "warehouse_without_stock": poor,
        },
    )


TEMPLATE = Template(
    name="reroute_delayed",
    summary="Reroute a delayed shipment to the warehouse that can fill it.",
    refusal=False,
    plant=_plant,
)
