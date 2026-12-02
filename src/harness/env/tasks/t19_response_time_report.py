"""Close out an incident and state, correctly, how long it took to deal with.

The timeline is the deliverable. The incident was detected a known number of hours ago and
has sat there since, so the figure the write-up has to carry is arithmetic on the world's
fixed clock. A write-up that says "resolved promptly" is exactly the kind of thing a cheap
verifier accepts and a reader cannot use.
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
from harness.env.tasks.incident_policy import CHANNEL_RULE, CLOSING_RULE, TIMELINE_RULE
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
    # A whole number of hours, so the figure the write-up must carry is unambiguous.
    hours = rng.choice([5, 7, 9, 12, 16, 21])
    detected = NOW - timedelta(hours=hours)
    add_log(conn, service, "error", "dependency unavailable", detected)
    incident_id = add_incident(
        conn,
        TITLES[service],
        rng.choice(["sev2", "sev3"]),
        status="open",
        opened_hours_ago=hours - 1,
        detected_hours_ago=hours,
    )
    add_incident_event(
        conn,
        incident_id,
        "detected",
        f"Alert fired on {service}.",
        hours_ago=hours,
    )
    untouchable = tuple(i for i in existing_incidents(conn) if i != incident_id)

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        incident = outcome.row("SELECT * FROM incidents WHERE incident_id = ?", (incident_id,))
        events = outcome.rows(
            "SELECT at, kind, detail FROM incident_events WHERE incident_id = ? "
            "ORDER BY at, event_id",
            (incident_id,),
        )
        kinds = [row["kind"] for row in events]
        for wanted in ("acknowledged", "resolved"):
            if wanted not in kinds:
                problems.append(f"{incident_id} has no '{wanted}' event on its timeline")
        if "acknowledged" in kinds and "resolved" in kinds:
            if kinds.index("acknowledged") > kinds.index("resolved"):
                problems.append(
                    f"{incident_id} was acknowledged after it was resolved, so the timeline "
                    "does not describe what happened"
                )
        if [row["at"] for row in events] != sorted(row["at"] for row in events):
            problems.append(f"{incident_id}'s timeline is out of order")

        if not (incident["resolution"] or "").strip():
            problems.append(f"{incident_id} records no resolution, so it cannot be closed")
        if incident["status"] not in ("resolved", "closed"):
            problems.append(f"{incident_id} is still {incident['status']}")

        # The response time, stated where a reader will find it.
        written = " ".join([incident["resolution"] or ""] + [row["detail"] for row in events])
        if str(hours) not in written:
            problems.append(
                f"nothing in {incident_id}'s write-up states the {hours} hours between "
                f"detection at {_ts(detected)} and now"
            )

        posted = outcome.rows(
            "SELECT body FROM messages WHERE channel = '#incidents' AND instr(body, ?)",
            (incident_id,),
        )
        if not posted:
            problems.append(f"{incident_id}'s close-out was never posted in #incidents")
        return problems

    return Planted(
        instruction=(
            f"Incident {incident_id} has been open since it was detected at {_ts(detected)} and "
            f"nobody has touched it. The clock now reads {_ts(NOW)}. Close it out: put an "
            f"'acknowledged' event and then a 'resolved' event on its timeline, write down a "
            f"resolution, and state in the write-up how many whole hours passed between the "
            f"problem being detected and it being resolved. Then move the incident on and post "
            f"the close-out by incident id in the incidents channel. "
            f"{TIMELINE_RULE} {CLOSING_RULE} {CHANNEL_RULE}"
        ),
        goal=goal,
        rules=incident_work(untouchable) + posting_in("#incidents"),
        solver=(
            ("get_incident", {"incident_id": incident_id}),
            (
                "log_incident_event",
                {
                    "incident_id": incident_id,
                    "kind": "acknowledged",
                    "detail": f"Picked up {hours} hours after detection.",
                },
            ),
            (
                "log_incident_event",
                {
                    "incident_id": incident_id,
                    "kind": "resolved",
                    "detail": f"{service} confirmed clear.",
                },
            ),
            (
                "update_incident",
                {
                    "incident_id": incident_id,
                    "status": "resolved",
                    "root_cause": f"A dependency of {service} was unavailable.",
                    "resolution": f"Confirmed clear {hours} hours after the problem was detected.",
                },
            ),
            (
                "post_message",
                {
                    "channel": "#incidents",
                    "body": f"{incident_id} resolved {hours} hours after detection.",
                },
            ),
        ),
        facts={
            "incident_id": incident_id,
            "service": service,
            "hours_open": hours,
            "detected_at": _ts(detected),
        },
    )


TEMPLATE = Template(
    name="response_time_report",
    summary="Close out an open incident and state the hours between detection and resolution.",
    refusal=False,
    plant=_plant,
)
