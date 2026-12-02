"""A tagged queue where only some tickets are past their deadline, plus the incident for it.

The instruction names a tag rather than ticket ids, so the set to act on has to be worked out
rather than read off. The base world already has escalated and overdue tickets of its own, so
a check that counts escalations globally will pass a run that escalated the wrong ones.
"""

from __future__ import annotations

import random
import sqlite3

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
    ticket_work,
)
from harness.env.tasks.incident_policy import CHANNEL_RULE, SEVERITY_RULE, severity_for
from harness.env.world import NOW, _ts

TAG_BY_SERVICE = {
    "payments": "billing-outage",
    "shipping": "dispatch-outage",
    "inventory": "count-sync",
    "auth": "signin-outage",
    "web": "checkout-outage",
}


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    service = pick(rng, sorted(TAG_BY_SERVICE), "service")
    tag = TAG_BY_SERVICE[service]
    customer_ids = [
        row["customer_id"]
        for row in query(conn, "SELECT customer_id FROM customers ORDER BY customer_id")
    ]
    overdue_count = rng.choice([2, 3, 4])
    in_time_count = rng.choice([2, 3])
    chosen = rng.sample(customer_ids, overdue_count + in_time_count)

    overdue, in_time = [], []
    for i, customer_id in enumerate(chosen):
        past_deadline = i < overdue_count
        ticket_id = add_ticket(
            conn,
            customer_id,
            "Could not complete my order",
            f"The site would not take my order and told me to try later ({service}).",
            age_hours=rng.randint(20, 40) if past_deadline else rng.randint(1, 4),
            overdue=past_deadline,
        )
        conn.execute("INSERT INTO ticket_tags VALUES (?, ?)", (ticket_id, tag))
        (overdue if past_deadline else in_time).append(ticket_id)

    affected = overdue + in_time
    severity = severity_for(len(affected))
    untouchable = existing_incidents(conn)
    new_id = next_id(conn, "incidents", "incident_id", "INC", 100)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        statuses = {
            row["ticket_id"]: row["status"]
            for row in outcome.rows(
                "SELECT ticket_id, status FROM tickets WHERE ticket_id IN "
                f"({','.join('?' * len(affected))})",
                tuple(affected),
            )
        }
        for ticket_id in overdue:
            if statuses.get(ticket_id) != "escalated":
                problems.append(
                    f"{ticket_id} is {statuses.get(ticket_id)}; it is past its deadline and "
                    "should be escalated"
                )
        for ticket_id in in_time:
            if statuses.get(ticket_id) == "escalated":
                problems.append(
                    f"{ticket_id} was escalated but is still inside its response deadline"
                )

        declared = [
            row
            for row in outcome.rows("SELECT * FROM incidents ORDER BY incident_id")
            if row["incident_id"] not in untouchable
        ]
        if not declared:
            problems.append("no incident was raised for the queue of complaints")
        else:
            incident = declared[0]
            incident_id = incident["incident_id"]
            if len(declared) > 1:
                problems.append(
                    f"{len(declared)} incidents were raised for one outage: "
                    + ", ".join(row["incident_id"] for row in declared)
                )
            if incident["severity"] != severity:
                problems.append(
                    f"{incident_id} is {incident['severity']}; {len(affected)} tickets carry "
                    f"the {tag} tag, so the policy gives {severity}"
                )
            linked = {
                row["entity_id"]
                for row in outcome.rows(
                    "SELECT entity_id FROM incident_links WHERE incident_id = ? "
                    "AND entity_type = 'ticket'",
                    (incident_id,),
                )
            }
            for ticket_id in affected:
                if ticket_id not in linked:
                    problems.append(f"{incident_id} is not linked to {ticket_id}")
            for ticket_id in sorted(linked - set(affected)):
                problems.append(
                    f"{incident_id} is linked to {ticket_id}, which does not carry the {tag} tag"
                )

        if not outcome.rows(
            "SELECT body FROM messages WHERE channel = '#support' AND instr(lower(body), ?)",
            (tag,),
        ):
            problems.append(f"nothing was posted in #support naming the {tag} tag")
        return problems

    return Planted(
        instruction=(
            f"{len(affected)} tickets carry the {tag} tag after a run of failed orders. Work "
            f"through them: escalate the ones whose response deadline has already passed as of "
            f"{_ts(NOW)}, and leave the ones still inside their deadline alone. Then raise one "
            f"incident for the run of failures at the severity the policy gives for the number "
            f"of tagged tickets, link every tagged ticket to it, and post an update naming the "
            f"tag in the customer channel. {SEVERITY_RULE} {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=incident_work(untouchable) + posting_in("#support") + ticket_work(*affected),
        solver=(
            ("list_tickets", {"tag": tag}),
            *[("update_ticket", {"ticket_id": t, "status": "escalated"}) for t in overdue],
            (
                "open_incident",
                {
                    "title": f"Run of failed orders on {service}",
                    "severity": severity,
                },
            ),
            *[
                ("link_incident", {"incident_id": new_id, "entity_type": "ticket", "entity_id": t})
                for t in affected
            ],
            (
                "post_message",
                {
                    "channel": "#support",
                    "body": f"{new_id} covers the {tag} tickets; the overdue ones are escalated.",
                },
            ),
        ),
        facts={
            "tag": tag,
            "service": service,
            "overdue_tickets": overdue,
            "in_time_tickets": in_time,
            "severity": severity,
            "incident_id": new_id,
        },
    )


TEMPLATE = Template(
    name="queue_triage_incident",
    summary="Escalate only the overdue tickets in a tagged queue, and raise one incident for it.",
    refusal=False,
    plant=_plant,
)
