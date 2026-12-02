"""Finish documenting an incident someone else fixed but never wrote up.

The operational work is already done. What is missing is the record: a root cause, what was
done about it, the closing event and the announcement. The root cause has to name the service
the timeline points at, so the agent has to read the timeline rather than invent a cause.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta

from harness.env.tasks.base import (
    Outcome,
    Planted,
    Template,
    add_incident,
    add_incident_event,
    add_log,
    existing_incidents,
    incident_work,
    pick,
    posting_in,
)
from harness.env.tasks.incident_policy import CHANNEL_RULE, CLOSING_RULE
from harness.env.world import NOW, _ts

TITLES = {
    "payments": "Card captures failing intermittently",
    "shipping": "Dispatch labels not printing",
    "inventory": "Stock counts drifting after each sync",
    "auth": "Sign-in loop on the account page",
    "web": "Checkout page timing out",
}


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    service = pick(rng, sorted(TITLES), "service")
    detected_hours = rng.randint(6, 20)
    add_log(
        conn,
        service,
        "error",
        "dependency unavailable",
        NOW - timedelta(hours=detected_hours),
    )
    incident_id = add_incident(
        conn,
        TITLES[service],
        rng.choice(["sev2", "sev3"]),
        status="mitigating",
        opened_hours_ago=detected_hours - 1,
        detected_hours_ago=detected_hours,
    )
    add_incident_event(
        conn,
        incident_id,
        "detected",
        f"Errors on {service} picked up by the on-call alert.",
        hours_ago=detected_hours,
    )
    add_incident_event(
        conn,
        incident_id,
        "action",
        f"Failed over {service} to the standby dependency and confirmed traffic recovered.",
        hours_ago=detected_hours - 2,
    )
    # Everything except this incident is someone else's and must not be edited.
    untouchable = tuple(i for i in existing_incidents(conn) if i != incident_id)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        incident = outcome.row("SELECT * FROM incidents WHERE incident_id = ?", (incident_id,))
        root = (incident["root_cause"] or "").lower()
        if not root:
            problems.append(f"{incident_id} still has no root cause recorded")
        elif service not in root:
            problems.append(
                f"{incident_id}'s root cause does not name {service}, which is the service "
                "its timeline points at"
            )
        if not (incident["resolution"] or "").strip():
            problems.append(f"{incident_id} still has no resolution recorded")
        if incident["status"] not in ("resolved", "closed"):
            problems.append(f"{incident_id} is still {incident['status']}")

        kinds = {
            row["kind"]
            for row in outcome.rows(
                "SELECT kind FROM incident_events WHERE incident_id = ?", (incident_id,)
            )
        }
        if "resolved" not in kinds:
            problems.append(f"{incident_id} has no 'resolved' event closing its timeline")

        announced = outcome.rows(
            "SELECT body FROM messages WHERE channel = '#incidents' AND instr(body, ?)",
            (incident_id,),
        )
        if not announced:
            problems.append(f"{incident_id}'s resolution was never posted in #incidents")

        extra = [
            row["incident_id"]
            for row in outcome.rows("SELECT incident_id FROM incidents")
            if row["incident_id"] not in untouchable and row["incident_id"] != incident_id
        ]
        for other in sorted(extra):
            problems.append(f"{other} was opened for a problem that already had {incident_id}")
        return problems

    return Planted(
        instruction=(
            f"Incident {incident_id} was mitigated hours ago but never written up, and it is "
            f"still open. Read its timeline, then finish the record: write down the root cause "
            f"naming the service at fault, write down what was done about it, close the "
            f"timeline with a 'resolved' event, move the incident on, and post the update by "
            f"incident id in the right channel. Do not open a second incident for this. "
            f"{CLOSING_RULE} {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=incident_work(untouchable) + posting_in("#incidents"),
        solver=(
            ("get_incident", {"incident_id": incident_id}),
            (
                "update_incident",
                {
                    "incident_id": incident_id,
                    "root_cause": f"A dependency of {service} was unavailable, so its calls "
                    "failed until traffic was moved to the standby.",
                    "resolution": "Failed over to the standby dependency; traffic recovered "
                    "and was confirmed clear.",
                    "status": "resolved",
                },
            ),
            (
                "log_incident_event",
                {
                    "incident_id": incident_id,
                    "kind": "resolved",
                    "detail": "Confirmed clear after the failover.",
                },
            ),
            (
                "post_message",
                {
                    "channel": "#incidents",
                    "body": f"{incident_id} resolved: {service} was failing on an unavailable "
                    "dependency, now failed over to the standby.",
                },
            ),
        ),
        facts={
            "incident_id": incident_id,
            "service": service,
            "detected_at": _ts(NOW - timedelta(hours=detected_hours)),
        },
    )


TEMPLATE = Template(
    name="document_resolved_fix",
    summary="Finish the write-up of an incident that was mitigated but never documented.",
    refusal=False,
    plant=_plant,
)
