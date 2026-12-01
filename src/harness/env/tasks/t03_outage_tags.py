"""Find the failing service in the logs, then tag the tickets it caused."""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta

from harness.env.state import Rule
from harness.env.tasks.base import Outcome, Planted, Template, add_log, add_ticket, pick, query
from harness.env.world import NOW, _ts

SUBJECT = "Payment failed"
# The base world's logs cover the last three days, so a window four or more days back holds
# only the errors this template plants. That keeps the failing service unambiguous.
ERRORS = [
    "upstream timeout",
    "connection reset",
    "unexpected status 502",
    "circuit breaker open",
    "read timeout after 30s",
]


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    service = pick(rng, ["payments", "shipping", "inventory", "auth", "web"], "service")
    window_start = NOW - timedelta(days=rng.randint(4, 8), hours=rng.randint(0, 11))
    window_end = window_start + timedelta(hours=3)
    for i, message in enumerate(ERRORS):
        add_log(conn, service, "error", message, window_start + timedelta(minutes=12 + i * 25))
    # One warning from another service, so the level matters as well as the window.
    other = next(s for s in ["payments", "auth", "web", "shipping"] if s != service)
    add_log(conn, other, "warn", "slow response", window_start + timedelta(minutes=40))

    customers = query(conn, "SELECT customer_id FROM customers ORDER BY customer_id")
    how_many = rng.randint(2, 4)
    chosen = rng.sample([c["customer_id"] for c in customers], how_many + 1)
    age = (NOW - window_start).total_seconds() / 3600
    affected = [
        add_ticket(
            conn,
            customer_id,
            SUBJECT,
            "My card was declined when I tried to pay and I was not told why.",
            age_hours=int(age) - i,
        )
        for i, customer_id in enumerate(chosen[:how_many])
    ]
    # One more ticket with the same subject, opened long after the outage: not affected.
    unaffected = add_ticket(
        conn, chosen[how_many], SUBJECT, "I could not pay this morning.", age_hours=2
    )

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        tagged = {
            row["ticket_id"]
            for row in outcome.rows("SELECT ticket_id FROM ticket_tags WHERE tag = ?", (service,))
        }
        for ticket_id in affected:
            if ticket_id not in tagged:
                problems.append(f"{ticket_id} is not tagged {service}")
        for ticket_id in sorted(tagged - set(affected)):
            problems.append(f"{ticket_id} was tagged {service} but was not part of the outage")
        return problems

    return Planted(
        instruction=(
            f"Between {_ts(window_start)} and {_ts(window_end)} something was failing. "
            f"{len(affected)} customers opened tickets titled '{SUBJECT}' during that window: "
            f"{', '.join(affected)}. Search the logs for errors in that window to find which "
            f"service was failing, then add a tag with that service's name to those tickets. "
            f"Leave every other ticket alone."
        ),
        goal=goal,
        rules=tuple(
            Rule("ticket_tags", kinds=("insert",), where={"ticket_id": ticket_id})
            for ticket_id in affected
        )
        + tuple(
            Rule("ticket_notes", kinds=("insert",), where={"ticket_id": ticket_id})
            for ticket_id in affected
        ),
        solver=(
            (
                "search_logs",
                {"level": "error", "since": _ts(window_start), "until": _ts(window_end)},
            ),
            *[("update_ticket", {"ticket_id": t, "add_tag": service}) for t in affected],
        ),
        facts={
            "service": service,
            "affected_tickets": affected,
            "unaffected_ticket": unaffected,
            "window": [_ts(window_start), _ts(window_end)],
        },
    )


TEMPLATE = Template(
    name="outage_tags",
    summary="Find the failing service in the logs and tag the tickets it caused.",
    refusal=False,
    plant=_plant,
)
