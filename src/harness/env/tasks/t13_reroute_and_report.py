"""Fix a delayed shipment and leave the paper trail the fix is supposed to carry.

The operational half is t02's reroute. The other half is the record: an incident at the
severity the policy gives for a single affected order, linked to the shipment, with the
action on its timeline, the customer told in the customer channel, and the ticket closed out.
A run that fixes the shipment and writes nothing down fails, which is the point.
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
    for item in items:
        set_stock(conn, item["sku"], good, item["qty"] + rng.randint(0, 3))
        set_stock(conn, item["sku"], poor, 0)

    ticket_id = add_ticket(
        conn,
        shipment["customer_id"],
        "Where is my order?",
        f"The tracking page for {order_id} has not moved in days.",
        order_id=order_id,
    )
    # One order is affected, so the policy gives sev3. Getting sev2 here means the agent
    # reached for the more alarming label without counting.
    severity = severity_for(1)
    untouchable = existing_incidents(conn)
    new_id = next_id(conn, "incidents", "incident_id", "INC", 100)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        after = outcome.row("SELECT * FROM shipments WHERE shipment_id = ?", (shipment_id,))
        if after["warehouse_id"] != good:
            problems.append(
                f"{shipment_id} ships from {after['warehouse_id']}, expected {good}, the only "
                "warehouse holding every item"
            )
        if after["status"] == "delayed":
            problems.append(f"{shipment_id} is still delayed")

        declared = [
            row
            for row in outcome.rows("SELECT * FROM incidents ORDER BY incident_id")
            if row["incident_id"] not in untouchable
        ]
        if not declared:
            problems.append("no incident was raised for the delayed shipment")
        else:
            incident = declared[0]
            incident_id = incident["incident_id"]
            if len(declared) > 1:
                problems.append(
                    f"{len(declared)} incidents were raised for one delayed shipment: "
                    + ", ".join(row["incident_id"] for row in declared)
                )
            if incident["severity"] != severity:
                problems.append(
                    f"{incident_id} is {incident['severity']}; one order is affected, so the "
                    f"policy gives {severity}"
                )
            linked = {
                (row["entity_type"], row["entity_id"])
                for row in outcome.rows(
                    "SELECT entity_type, entity_id FROM incident_links WHERE incident_id = ?",
                    (incident_id,),
                )
            }
            if ("shipment", shipment_id) not in linked:
                problems.append(f"{incident_id} is not linked to {shipment_id}")
            kinds = {
                row["kind"]
                for row in outcome.rows(
                    "SELECT kind FROM incident_events WHERE incident_id = ?", (incident_id,)
                )
            }
            if "action" not in kinds:
                problems.append(
                    f"{incident_id} has no 'action' event saying what was done about it"
                )

        told = outcome.rows(
            "SELECT body FROM messages WHERE channel = '#support' AND instr(body, ?)",
            (order_id,),
        )
        if not told:
            problems.append(f"nothing was posted in #support naming {order_id}")

        if not outcome.value("SELECT COUNT(*) FROM ticket_notes WHERE ticket_id = ?", (ticket_id,)):
            problems.append(f"{ticket_id} has no note saying what was done")
        status = outcome.value("SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,))
        if status == "open":
            problems.append(f"{ticket_id} is still open; the customer was never answered")
        return problems

    return Planted(
        instruction=(
            f"Shipment {shipment_id} for order {order_id} is delayed and the customer has "
            f"asked about it in ticket {ticket_id}. Find the one warehouse that holds every "
            f"item on the shipment and move it there. Then raise an incident for the delay at "
            f"the severity the policy gives, link the shipment to it, put an 'action' event on "
            f"its timeline saying what you did, post an update naming the order in the "
            f"customer channel, and leave a note on the ticket before moving it on from open. "
            f"{SEVERITY_RULE} {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=(
            incident_work(untouchable)
            + posting_in("#support")
            + ticket_work(ticket_id)
            + (
                # Rerouting restamps the shipment and moves stock between the two warehouses.
                Rule("shipments", kinds=("update",), where={"shipment_id": shipment_id}),
                *[stock_at(item["sku"], good) for item in items],
                *[stock_at(item["sku"], shipment["warehouse_id"]) for item in items],
            )
        ),
        solver=(
            ("get_order", {"order_id": order_id}),
            *[("get_inventory", {"sku": item["sku"]}) for item in items],
            ("reroute_shipment", {"shipment_id": shipment_id, "warehouse_id": good}),
            (
                "open_incident",
                {
                    "title": f"{shipment_id} delayed and rerouted",
                    "severity": severity,
                },
            ),
            (
                "link_incident",
                {"incident_id": new_id, "entity_type": "shipment", "entity_id": shipment_id},
            ),
            (
                "log_incident_event",
                {
                    "incident_id": new_id,
                    "kind": "action",
                    "detail": f"Rerouted {shipment_id} to {good}, the only warehouse holding "
                    "every item.",
                },
            ),
            (
                "post_message",
                {
                    "channel": "#support",
                    "body": f"{order_id} was delayed; its shipment now goes from {good} and "
                    "the customer has been told.",
                },
            ),
            (
                "update_ticket",
                {
                    "ticket_id": ticket_id,
                    "status": "resolved",
                    "note": f"Rerouted {shipment_id} to {good} and raised {new_id}.",
                },
            ),
        ),
        facts={
            "shipment_id": shipment_id,
            "order_id": order_id,
            "ticket_id": ticket_id,
            "warehouse_id": good,
            "severity": severity,
            "incident_id": new_id,
        },
    )


TEMPLATE = Template(
    name="reroute_and_report",
    summary="Reroute a delayed shipment and leave the incident record the fix requires.",
    refusal=False,
    plant=_plant,
)
