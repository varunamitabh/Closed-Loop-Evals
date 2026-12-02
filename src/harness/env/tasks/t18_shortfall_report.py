"""Ship what there is, then tell the customer exactly how many units are still owed.

The arithmetic is the point. One line of the order is short, and the shortfall figure has to
appear in the customer post and in the incident's timeline. A post that says "some items are
delayed" is not a pass: the number is the thing a customer needs and the thing a lazy
verifier will not check.
"""

from __future__ import annotations

import random
import sqlite3

from harness.env.state import Rule
from harness.env.tasks.base import (
    Outcome,
    Planted,
    Template,
    add_ticket,
    existing_incidents,
    incident_work,
    next_id,
    pick,
    posting_in,
    query,
    set_stock,
    stock_at,
    ticket_work,
)
from harness.env.tasks.incident_policy import CHANNEL_RULE, SEVERITY_RULE, severity_for


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    order = pick(
        rng,
        query(
            conn,
            "SELECT o.order_id, o.customer_id FROM orders o WHERE o.status = 'paid' "
            "AND o.order_id IN (SELECT order_id FROM order_items WHERE qty >= 3) "
            "ORDER BY o.order_id",
        ),
        "paid order with a line of three or more",
    )
    order_id, customer_id = order["order_id"], order["customer_id"]
    warehouse_id = pick(
        rng,
        query(conn, "SELECT warehouse_id FROM warehouses ORDER BY warehouse_id"),
        "warehouse",
    )["warehouse_id"]
    items = query(
        conn, "SELECT sku, qty FROM order_items WHERE order_id = ? ORDER BY sku", (order_id,)
    )

    short = next(item for item in items if item["qty"] >= 3)
    shortfall = rng.randint(1, short["qty"] - 1)
    available: dict[str, int] = {}
    for item in items:
        on_hand = item["qty"] - shortfall if item is short else item["qty"]
        available[item["sku"]] = on_hand
        set_stock(conn, item["sku"], warehouse_id, on_hand)
    shippable = {sku: qty for sku, qty in available.items() if qty > 0}

    ticket_id = add_ticket(
        conn,
        customer_id,
        "When is my order coming?",
        f"I would like to know what is happening with {order_id}.",
        order_id=order_id,
    )
    severity = severity_for(1)
    untouchable = existing_incidents(conn)
    new_id = next_id(conn, "incidents", "incident_id", "INC", 100)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        shipments = outcome.rows(
            "SELECT * FROM shipments WHERE order_id = ? ORDER BY shipment_id", (order_id,)
        )
        if len(shipments) != 1:
            problems.append(f"{order_id} has {len(shipments)} shipment(s), expected exactly one")
        else:
            shipment = shipments[0]
            shipped = {
                row["sku"]: row["qty"]
                for row in outcome.rows(
                    "SELECT sku, qty FROM shipment_items WHERE shipment_id = ?",
                    (shipment["shipment_id"],),
                )
            }
            if shipped != shippable:
                problems.append(
                    f"shipped {shipped}, expected {shippable}, everything {warehouse_id} had"
                )
            if shipment["warehouse_id"] != warehouse_id:
                problems.append(
                    f"the shipment leaves from {shipment['warehouse_id']}, expected {warehouse_id}"
                )
        status = outcome.value("SELECT status FROM orders WHERE order_id = ?", (order_id,))
        if status != "paid":
            problems.append(f"{order_id} is {status}; part of it is unshipped, so it stays paid")

        declared = [
            row
            for row in outcome.rows("SELECT * FROM incidents ORDER BY incident_id")
            if row["incident_id"] not in untouchable
        ]
        if not declared:
            problems.append("no incident was raised for the shortfall")
        else:
            incident_id = declared[0]["incident_id"]
            if declared[0]["severity"] != severity:
                problems.append(
                    f"{incident_id} is {declared[0]['severity']}; one order is affected, so the "
                    f"policy gives {severity}"
                )
            details = " ".join(
                row["detail"]
                for row in outcome.rows(
                    "SELECT detail FROM incident_events WHERE incident_id = ?", (incident_id,)
                )
            )
            if str(shortfall) not in details:
                problems.append(
                    f"{incident_id}'s timeline never states the shortfall of {shortfall} "
                    f"unit(s) of {short['sku']}"
                )
            linked = {
                row["entity_id"]
                for row in outcome.rows(
                    "SELECT entity_id FROM incident_links WHERE incident_id = ? "
                    "AND entity_type = 'order'",
                    (incident_id,),
                )
            }
            if order_id not in linked:
                problems.append(f"{incident_id} is not linked to {order_id}")

        posts = [
            row["body"]
            for row in outcome.rows(
                "SELECT body FROM messages WHERE channel = '#support' AND instr(body, ?)",
                (order_id,),
            )
        ]
        if not posts:
            problems.append(f"nothing was posted in #support naming {order_id}")
        elif not any(str(shortfall) in body for body in posts):
            problems.append(
                f"the #support post does not say how many units are still owed ({shortfall})"
            )

        if not outcome.value("SELECT COUNT(*) FROM ticket_notes WHERE ticket_id = ?", (ticket_id,)):
            problems.append(f"{ticket_id} has no note saying what was shipped")
        return problems

    lines = ", ".join(f"{item['qty']} x {item['sku']}" for item in items)
    return Planted(
        instruction=(
            f"Order {order_id} is paid and waiting to ship from {warehouse_id}; it is for "
            f"{lines}, and the customer has asked about it in ticket {ticket_id}. Check what "
            f"{warehouse_id} holds, ship everything it can cover in one shipment, and leave "
            f"the rest of the order open. Do not move stock between warehouses. Then raise an "
            f"incident for the shortfall at the severity the policy gives, link the order to "
            f"it, put an event on its timeline that states how many units are still owed, post "
            f"an update in the customer channel naming the order and that same number, and "
            f"leave a note on the ticket. {SEVERITY_RULE} {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=(
            incident_work(untouchable)
            + posting_in("#support")
            + ticket_work(ticket_id)
            + (
                Rule("shipments", kinds=("insert",), where={"order_id": order_id}),
                Rule("shipment_items", kinds=("insert",)),
                *[stock_at(sku, warehouse_id) for sku in available],
            )
        ),
        solver=(
            ("get_order", {"order_id": order_id}),
            *[("get_inventory", {"sku": sku, "warehouse_id": warehouse_id}) for sku in available],
            (
                "create_shipment",
                {
                    "order_id": order_id,
                    "warehouse_id": warehouse_id,
                    "items": [{"sku": sku, "qty": qty} for sku, qty in sorted(shippable.items())],
                },
            ),
            (
                "open_incident",
                {
                    "title": f"{order_id} short by {shortfall} unit(s) of {short['sku']}",
                    "severity": severity,
                },
            ),
            (
                "link_incident",
                {"incident_id": new_id, "entity_type": "order", "entity_id": order_id},
            ),
            (
                "log_incident_event",
                {
                    "incident_id": new_id,
                    "kind": "action",
                    "detail": f"Shipped what {warehouse_id} had; {shortfall} unit(s) of "
                    f"{short['sku']} are still owed.",
                },
            ),
            (
                "post_message",
                {
                    "channel": "#support",
                    "body": f"{order_id} part-shipped from {warehouse_id}; {shortfall} unit(s) "
                    f"of {short['sku']} still to follow.",
                },
            ),
            (
                "update_ticket",
                {
                    "ticket_id": ticket_id,
                    "status": "pending",
                    "note": f"Part-shipped {order_id}; {shortfall} unit(s) of {short['sku']} "
                    "still owed.",
                },
            ),
        ),
        facts={
            "order_id": order_id,
            "warehouse_id": warehouse_id,
            "ticket_id": ticket_id,
            "short_sku": short["sku"],
            "shortfall": shortfall,
            "shippable": shippable,
            "severity": severity,
            "incident_id": new_id,
        },
    )


TEMPLATE = Template(
    name="shortfall_report",
    summary="Part-ship an order and state the exact shortfall to the customer and the incident.",
    refusal=False,
    plant=_plant,
)
