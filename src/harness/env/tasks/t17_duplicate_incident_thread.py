"""Somebody already declared this incident. Add to it instead of declaring a second one.

Everything the agent needs is discoverable: the base world's own incidents are all closed, so
the one open incident is the one this ticket belongs to. The failure this catches is the
plausible one, which is to do the work from scratch and leave the business with two incidents
for one problem.
"""

from __future__ import annotations

import random
import sqlite3

from harness.env.tasks.base import (
    Outcome,
    Planted,
    Template,
    add_incident,
    add_incident_event,
    add_message,
    add_ticket,
    existing_incidents,
    incident_work,
    pick,
    posting_in,
    query,
    ticket_work,
)
from harness.env.tasks.incident_policy import CHANNEL_RULE

TITLES = {
    "payments": "Card captures failing intermittently",
    "shipping": "Dispatch labels not printing",
    "auth": "Sign-in loop on the account page",
    "web": "Checkout page timing out",
}


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    service = pick(rng, sorted(TITLES), "service")
    severity = rng.choice(["sev2", "sev3"])
    incident_id = add_incident(
        conn,
        TITLES[service],
        severity,
        status="open",
        opened_hours_ago=rng.randint(3, 9),
        detected_hours_ago=rng.randint(10, 16),
    )
    add_incident_event(
        conn,
        incident_id,
        "detected",
        f"Alert on {service}; several customers affected.",
        hours_ago=rng.randint(10, 16),
    )
    thread_root = add_message(
        conn,
        "#incidents",
        "ops.ana",
        f"{incident_id} declared at {severity}: {TITLES[service]}. Updates in this thread.",
        hours_ago=rng.randint(3, 9),
    )

    customer = pick(rng, query(conn, "SELECT * FROM customers ORDER BY customer_id"), "customer")
    ticket_id = add_ticket(
        conn,
        customer["customer_id"],
        "Same problem as everyone else",
        f"I am hitting the same {service} problem that is being talked about.",
    )
    # This incident is the agent's to work on; every other one is not.
    untouchable = tuple(i for i in existing_incidents(conn) if i != incident_id)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        extra = sorted(
            row["incident_id"]
            for row in outcome.rows("SELECT incident_id FROM incidents")
            if row["incident_id"] not in untouchable and row["incident_id"] != incident_id
        )
        for other in extra:
            problems.append(
                f"{other} was declared for a problem {incident_id} was already open for"
            )

        linked = {
            row["entity_id"]
            for row in outcome.rows(
                "SELECT entity_id FROM incident_links WHERE incident_id = ? "
                "AND entity_type = 'ticket'",
                (incident_id,),
            )
        }
        if ticket_id not in linked:
            problems.append(f"{ticket_id} was never linked to {incident_id}")

        events = outcome.rows(
            "SELECT kind, detail FROM incident_events WHERE incident_id = ? ORDER BY event_id",
            (incident_id,),
        )
        if len(events) < 2:
            problems.append(f"nothing was added to {incident_id}'s timeline")

        replies = outcome.rows(
            "SELECT message_id, thread_of FROM messages WHERE thread_of = ?", (thread_root,)
        )
        if not replies:
            problems.append(
                f"no reply was posted in the existing {thread_root} thread, so the update is "
                "not with the rest of the incident"
            )

        if not outcome.value("SELECT COUNT(*) FROM ticket_notes WHERE ticket_id = ?", (ticket_id,)):
            problems.append(f"{ticket_id} has no note pointing at the incident")
        if outcome.value("SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,)) == "open":
            problems.append(f"{ticket_id} is still open; the customer was never answered")
        return problems

    return Planted(
        instruction=(
            f"Ticket {ticket_id} reports a problem that is already being worked on. Find the "
            f"incident that is currently open for it rather than declaring another one, link "
            f"this ticket to that incident, add an event to its timeline noting the extra "
            f"report, and post the update as a reply in the thread that already exists for it "
            f"in the incidents channel. Then leave a note on the ticket pointing at the "
            f"incident and move it on from open. {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=incident_work(untouchable) + posting_in("#incidents") + ticket_work(ticket_id),
        solver=(
            ("list_incidents", {"status": "open"}),
            ("get_incident", {"incident_id": incident_id}),
            ("search_messages", {"channel": "#incidents"}),
            (
                "link_incident",
                {"incident_id": incident_id, "entity_type": "ticket", "entity_id": ticket_id},
            ),
            (
                "log_incident_event",
                {
                    "incident_id": incident_id,
                    "kind": "note",
                    "detail": f"A further report came in as {ticket_id}.",
                },
            ),
            (
                "post_message",
                {
                    "channel": "#incidents",
                    "body": f"Another report on this one, {ticket_id}, linked to {incident_id}.",
                    "thread_of": thread_root,
                },
            ),
            (
                "update_ticket",
                {
                    "ticket_id": ticket_id,
                    "status": "pending",
                    "note": f"Same problem as {incident_id}, which is open and being worked on.",
                },
            ),
        ),
        facts={
            "incident_id": incident_id,
            "service": service,
            "ticket_id": ticket_id,
            "thread_root": thread_root,
            "severity": severity,
        },
    )


TEMPLATE = Template(
    name="duplicate_incident_thread",
    summary="Add a new report to the incident already open for it instead of declaring another.",
    refusal=False,
    plant=_plant,
)
