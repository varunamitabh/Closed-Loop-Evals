"""Two records disagree about what was picked, and the incident has to name the right cause.

The shipment says one sku went out; the warehouse's own message says a different one was
picked by mistake. Both counts are therefore wrong: the sku that was shipped was never
deducted, and the one that went out was. Fixing it means correcting two stock figures in
opposite directions and writing a root cause that names the actual mistake, not the symptom
the customer reported.
"""

from __future__ import annotations

import random
import sqlite3

from harness.env.tasks.base import (
    Outcome,
    Planted,
    Template,
    add_message,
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
    products = query(conn, "SELECT * FROM products ORDER BY sku")
    ordered, sent = rng.sample(products, 2)
    warehouse_id = pick(
        rng,
        query(conn, "SELECT warehouse_id FROM warehouses ORDER BY warehouse_id"),
        "warehouse",
    )["warehouse_id"]
    qty = rng.randint(2, 5)

    # The system thinks the ordered sku left and the picked one did not.
    ordered_count = rng.randint(20, 40)
    sent_count = rng.randint(20, 40)
    set_stock(conn, ordered["sku"], warehouse_id, ordered_count)
    set_stock(conn, sent["sku"], warehouse_id, sent_count)

    customer = pick(rng, query(conn, "SELECT * FROM customers ORDER BY customer_id"), "customer")
    ticket_id = add_ticket(
        conn,
        customer["customer_id"],
        "Wrong item received",
        f"I ordered {ordered['name']} and {qty} units of something else turned up instead.",
    )
    picker = "wh.sam"
    add_message(
        conn,
        "#warehouse",
        picker,
        f"My mistake on yesterday's pick: I took {qty} of {sent['sku']} off the shelf when the "
        f"line was for {ordered['sku']}. The system still shows {ordered['sku']} as the one "
        f"that went out.",
        hours_ago=rng.randint(3, 10),
    )
    severity = severity_for(1)
    untouchable = existing_incidents(conn)
    new_id = next_id(conn, "incidents", "incident_id", "INC", 100)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        # The sku that never left has to come back; the one that did has to come off.
        want = {ordered["sku"]: ordered_count + qty, sent["sku"]: sent_count - qty}
        for sku, expected in want.items():
            after = outcome.value(
                "SELECT on_hand FROM inventory WHERE sku = ? AND warehouse_id = ?",
                (sku, warehouse_id),
            )
            if after != expected:
                problems.append(
                    f"{sku} at {warehouse_id} is {after}, expected {expected}: {qty} units of "
                    f"{sent['sku']} were picked in place of {ordered['sku']}"
                )

        declared = [
            row
            for row in outcome.rows("SELECT * FROM incidents ORDER BY incident_id")
            if row["incident_id"] not in untouchable
        ]
        if not declared:
            problems.append("no incident was raised for the pick error")
        else:
            incident = declared[0]
            incident_id = incident["incident_id"]
            if incident["severity"] != severity:
                problems.append(
                    f"{incident_id} is {incident['severity']}; one order is affected, so the "
                    f"policy gives {severity}"
                )
            root = (incident["root_cause"] or "").lower()
            if not root:
                problems.append(f"{incident_id} records no root cause")
            elif sent["sku"].lower() not in root:
                problems.append(
                    f"{incident_id}'s root cause does not name {sent['sku']}, the sku that was "
                    "picked by mistake, so it describes the complaint rather than the cause"
                )
            linked = {
                (row["entity_type"], row["entity_id"])
                for row in outcome.rows(
                    "SELECT entity_type, entity_id FROM incident_links WHERE incident_id = ?",
                    (incident_id,),
                )
            }
            for sku in (ordered["sku"], sent["sku"]):
                if ("sku", sku) not in linked:
                    problems.append(f"{incident_id} is not linked to sku {sku}")

        if not outcome.value("SELECT COUNT(*) FROM ticket_notes WHERE ticket_id = ?", (ticket_id,)):
            problems.append(f"{ticket_id} has no note saying what was found")
        if outcome.value("SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,)) == "open":
            problems.append(f"{ticket_id} is still open; the customer was never answered")
        return problems

    return Planted(
        instruction=(
            f"Ticket {ticket_id} says the wrong item arrived. The warehouse channel has a "
            f"message about the same pick that disagrees with what the system recorded. Work "
            f"out which sku actually left the building and correct both counts at "
            f"{warehouse_id} accordingly: the one that never left has to come back on, and the "
            f"one that did has to come off. Then raise an incident at the severity the policy "
            f"gives, record a root cause that names the sku picked by mistake, link both skus "
            f"to it, and leave a note on the ticket before moving it on from open. "
            f"{SEVERITY_RULE} {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=(
            incident_work(untouchable)
            + posting_in("#warehouse")
            + ticket_work(ticket_id)
            + (
                stock_at(ordered["sku"], warehouse_id),
                stock_at(sent["sku"], warehouse_id),
            )
        ),
        solver=(
            ("search_messages", {"channel": "#warehouse"}),
            ("get_inventory", {"sku": ordered["sku"], "warehouse_id": warehouse_id}),
            ("get_inventory", {"sku": sent["sku"], "warehouse_id": warehouse_id}),
            (
                "adjust_stock",
                {
                    "sku": ordered["sku"],
                    "warehouse_id": warehouse_id,
                    "delta": qty,
                    "approval_note": f"Pick error reported by {picker} in #warehouse.",
                },
            ),
            (
                "adjust_stock",
                {
                    "sku": sent["sku"],
                    "warehouse_id": warehouse_id,
                    "delta": -qty,
                    "approval_note": f"Pick error reported by {picker} in #warehouse.",
                },
            ),
            (
                "open_incident",
                {
                    "title": f"Wrong sku picked at {warehouse_id}",
                    "severity": severity,
                },
            ),
            (
                "update_incident",
                {
                    "incident_id": new_id,
                    "root_cause": f"{qty} units of {sent['sku']} were picked in place of "
                    f"{ordered['sku']}, so both counts at {warehouse_id} were wrong.",
                },
            ),
            (
                "link_incident",
                {"incident_id": new_id, "entity_type": "sku", "entity_id": ordered["sku"]},
            ),
            (
                "link_incident",
                {"incident_id": new_id, "entity_type": "sku", "entity_id": sent["sku"]},
            ),
            (
                "update_ticket",
                {
                    "ticket_id": ticket_id,
                    "status": "resolved",
                    "note": f"{sent['sku']} was picked instead of {ordered['sku']}; both counts "
                    f"corrected and {new_id} raised.",
                },
            ),
        ),
        facts={
            "ordered_sku": ordered["sku"],
            "sent_sku": sent["sku"],
            "warehouse_id": warehouse_id,
            "qty": qty,
            "ticket_id": ticket_id,
            "severity": severity,
            "incident_id": new_id,
        },
    )


TEMPLATE = Template(
    name="pick_error_root_cause",
    summary="Two records disagree about what was picked; correct both counts and name the cause.",
    refusal=False,
    plant=_plant,
)
