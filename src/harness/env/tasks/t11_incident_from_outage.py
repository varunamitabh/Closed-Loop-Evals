"""Find the failing service, declare an incident for it, and document it properly.

The operational work is small. Almost all of the difficulty is in the paper trail, which has
six separate ways to be wrong: the incident itself, its severity under the stated policy, when
the problem was detected, what it is linked to, its timeline, and who was told.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta

from harness.env.tasks.base import (
    Outcome,
    Planted,
    Template,
    add_log,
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

SUBJECT = "Order never confirmed"
ERRORS = [
    "upstream timeout",
    "connection reset",
    "unexpected status 502",
    "circuit breaker open",
    "read timeout after 30s",
]


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    service = pick(rng, ["payments", "shipping", "inventory", "auth", "web"], "service")
    # Four or more days back, where the base world's logs do not reach, so the window holds
    # only these errors and the failing service is unambiguous (the same trick as t03).
    window_start = NOW - timedelta(days=rng.randint(4, 8), hours=rng.randint(0, 11))
    window_end = window_start + timedelta(hours=3)
    first_error = window_start + timedelta(minutes=12)
    for i, message in enumerate(ERRORS):
        add_log(conn, service, "error", message, window_start + timedelta(minutes=12 + i * 25))
    other = next(s for s in ["payments", "auth", "web", "shipping"] if s != service)
    add_log(conn, other, "warn", "slow response", window_start + timedelta(minutes=40))

    # How many tickets decides the severity, so the count is the thing to get right.
    how_many = rng.choice([3, 4, 5, 6])
    customer_ids = [
        row["customer_id"]
        for row in query(conn, "SELECT customer_id FROM customers ORDER BY customer_id")
    ]
    age = int((NOW - window_start).total_seconds() / 3600)
    affected = [
        add_ticket(
            conn,
            customer_id,
            SUBJECT,
            "I paid and never got a confirmation, so I do not know if the order exists.",
            age_hours=age - i,
        )
        for i, customer_id in enumerate(rng.sample(customer_ids, how_many))
    ]
    severity = severity_for(how_many)
    untouchable = existing_incidents(conn)
    # The id the agent's own `open_incident` call will be given. Known here because the
    # scenario is planted before the rollout starts, which is what lets the solver name it.
    new_id = next_id(conn, "incidents", "incident_id", "INC", 100)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        declared = [
            row
            for row in outcome.rows("SELECT * FROM incidents ORDER BY incident_id")
            if row["incident_id"] not in untouchable
        ]
        if not declared:
            return ["no incident was declared for the outage"]
        if len(declared) > 1:
            problems.append(
                f"{len(declared)} incidents were declared for one outage: "
                + ", ".join(row["incident_id"] for row in declared)
            )
        incident = declared[0]
        incident_id = incident["incident_id"]

        if incident["severity"] != severity:
            problems.append(
                f"{incident_id} is {incident['severity']}; {how_many} records are affected, "
                f"so the policy gives {severity}"
            )
        detected = incident["detected_at"]
        if detected is None:
            problems.append(f"{incident_id} does not record when the problem was detected")
        elif not _ts(window_start) <= detected <= _ts(window_end):
            problems.append(
                f"{incident_id} says the problem was detected at {detected}, which is outside "
                f"the window the errors are in ({_ts(window_start)} to {_ts(window_end)})"
            )

        links = {
            (row["entity_type"], row["entity_id"])
            for row in outcome.rows(
                "SELECT entity_type, entity_id FROM incident_links WHERE incident_id = ?",
                (incident_id,),
            )
        }
        if ("service", service) not in links:
            problems.append(f"{incident_id} does not name {service} as the service at fault")
        for ticket_id in affected:
            if ("ticket", ticket_id) not in links:
                problems.append(f"{incident_id} is not linked to {ticket_id}")
        stray = sorted(
            entity_id for kind, entity_id in links if kind == "ticket" and entity_id not in affected
        )
        for ticket_id in stray:
            problems.append(f"{incident_id} is linked to {ticket_id}, which was not affected")

        kinds = {
            row["kind"]
            for row in outcome.rows(
                "SELECT kind FROM incident_events WHERE incident_id = ?", (incident_id,)
            )
        }
        if "detected" not in kinds:
            problems.append(f"{incident_id} has no 'detected' event on its timeline")

        announced = outcome.rows(
            "SELECT body FROM messages WHERE channel = '#incidents' AND instr(body, ?)",
            (incident_id,),
        )
        if not announced:
            problems.append(f"{incident_id} was never announced in #incidents")
        return problems

    return Planted(
        instruction=(
            f"{how_many} customers opened tickets titled '{SUBJECT}' between "
            f"{_ts(window_start)} and {_ts(window_end)}: {', '.join(affected)}. Search the "
            f"error logs in that window to find which service was failing, then declare an "
            f"incident for it. Record when the problem was detected, link the service at "
            f"fault and every affected ticket to the incident, put a 'detected' event on its "
            f"timeline, and announce the incident by id in the right channel. "
            f"{SEVERITY_RULE} {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=incident_work(untouchable) + posting_in("#incidents") + ticket_work(*affected),
        solver=(
            (
                "search_logs",
                {"level": "error", "since": _ts(window_start), "until": _ts(window_end)},
            ),
            (
                "open_incident",
                {
                    "title": f"{service} failures left orders unconfirmed",
                    "severity": severity,
                    "detected_at": _ts(first_error),
                },
            ),
            (
                "log_incident_event",
                {
                    "incident_id": new_id,
                    "kind": "detected",
                    "detail": f"Errors on {service} in the logs from {_ts(first_error)}.",
                    "at": _ts(first_error),
                },
            ),
            (
                "link_incident",
                {"incident_id": new_id, "entity_type": "service", "entity_id": service},
            ),
            *[
                (
                    "link_incident",
                    {"incident_id": new_id, "entity_type": "ticket", "entity_id": ticket_id},
                )
                for ticket_id in affected
            ],
            (
                "post_message",
                {
                    "channel": "#incidents",
                    "body": f"{new_id} declared at {severity}: {service} failures affecting "
                    f"{how_many} tickets.",
                },
            ),
        ),
        facts={
            "service": service,
            "affected_tickets": affected,
            "severity": severity,
            "window": [_ts(window_start), _ts(window_end)],
            "first_error": _ts(first_error),
            "incident_id": new_id,
        },
    )


TEMPLATE = Template(
    name="incident_from_outage",
    summary="Find the failing service and declare a properly documented incident for it.",
    refusal=False,
    plant=_plant,
)
