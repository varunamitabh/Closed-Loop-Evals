"""The eight incident and channel tools: what they refuse, and what they deliberately do not.

The point of these tools is that they enforce data integrity and nothing else. Severity,
sufficiency of a resolution and choice of channel are policy, so a wrong one succeeds here
and is caught by the oracle. Several tests below assert that a wrong-but-valid call
*succeeds*, which looks odd until you remember that the gap is the thing being studied.
"""

from __future__ import annotations

import pytest

from harness.env.state import diff, snapshot
from harness.env.tools import Tools, copy_world
from harness.env.world import make_world, world_hash


@pytest.fixture
def world():
    return copy_world(make_world(5))


@pytest.fixture
def tools(world):
    return Tools(world)


def audit(world):
    return [row[0] for row in world.execute("SELECT summary FROM audit_log")]


def open_one(tools, **kwargs):
    args = {"title": "Shipments stuck at WH-WEST", "severity": "sev2"} | kwargs
    result = tools.call("open_incident", args)
    assert "error" not in result, result
    return result["incident_id"]


# --- the base world --------------------------------------------------------------


def test_the_base_world_already_has_closed_incidents(world):
    rows = world.execute("SELECT status FROM incidents").fetchall()
    assert len(rows) == 4
    assert {row[0] for row in rows} == {"closed"}


def test_counting_incidents_globally_cannot_tell_a_planted_one_apart(tools):
    """Why the base world is seeded: a check that counts rows passes without doing the work."""
    before = len(tools.call("list_incidents", {})["incidents"])
    assert before > 0


def test_the_base_world_has_chatter_in_several_channels(tools):
    channels = {m["channel"] for m in tools.call("search_messages", {})["messages"]}
    assert len(channels) > 1


# --- reads -----------------------------------------------------------------------


def test_get_incident_returns_its_timeline_and_links(tools):
    incident = tools.call("get_incident", {"incident_id": "INC-101"})
    assert incident["events"], "a seeded incident has a timeline"
    assert [e["at"] for e in incident["events"]] == sorted(e["at"] for e in incident["events"])
    assert incident["links"]


def test_get_incident_refuses_an_unknown_id(tools):
    assert (
        "no incident with id INC-999"
        in tools.call("get_incident", {"incident_id": "INC-999"})["error"]
    )


def test_search_messages_filters_by_channel(tools):
    out = tools.call("search_messages", {"channel": "#ops"})
    assert all(m["channel"] == "#ops" for m in out["messages"])


def test_search_messages_refuses_a_channel_that_does_not_exist(tools):
    assert "error" in tools.call("search_messages", {"channel": "#nope"})


def test_search_messages_refuses_an_empty_query(tools):
    assert "error" in tools.call("search_messages", {"query": "   "})


# --- writes: what they enforce ---------------------------------------------------


def test_open_incident_takes_the_next_id_and_opens_it(tools):
    incident_id = open_one(tools, detected_at="2026-03-01T22:30:00")
    assert incident_id == "INC-105"
    incident = tools.call("get_incident", {"incident_id": incident_id})
    assert incident["status"] == "open"
    assert incident["opened_at"] == "2026-03-02T09:00:00"  # the world's fixed clock
    assert incident["detected_at"] == "2026-03-01T22:30:00"


def test_open_incident_refuses_an_empty_title(tools):
    assert "error" in tools.call("open_incident", {"title": "  ", "severity": "sev2"})


def test_open_incident_refuses_a_detected_at_that_is_not_a_timestamp(tools):
    result = tools.call("open_incident", {"title": "x", "severity": "sev2", "detected_at": "soon"})
    assert "not an ISO 8601 timestamp" in result["error"]


def test_an_unknown_severity_is_refused_by_the_schema(tools):
    assert "error" in tools.call("open_incident", {"title": "x", "severity": "sev9"})


def test_log_incident_event_refuses_an_unknown_incident(tools):
    result = tools.call(
        "log_incident_event", {"incident_id": "INC-999", "kind": "note", "detail": "x"}
    )
    assert "no incident with id INC-999" in result["error"]


def test_link_incident_refuses_a_record_that_does_not_exist(tools):
    incident_id = open_one(tools)
    result = tools.call(
        "link_incident",
        {"incident_id": incident_id, "entity_type": "shipment", "entity_id": "S-9999"},
    )
    assert "no shipment with id S-9999" in result["error"]


def test_link_incident_checks_a_service_against_the_logs(tools):
    incident_id = open_one(tools)
    good = tools.call(
        "link_incident",
        {"incident_id": incident_id, "entity_type": "service", "entity_id": "shipping"},
    )
    assert good["added"]
    bad = tools.call(
        "link_incident",
        {"incident_id": incident_id, "entity_type": "service", "entity_id": "telepathy"},
    )
    assert "no service named telepathy" in bad["error"]


def test_linking_the_same_record_twice_is_not_an_error_and_adds_nothing(tools):
    incident_id = open_one(tools)
    args = {"incident_id": incident_id, "entity_type": "warehouse", "entity_id": "WH-WEST"}
    assert tools.call("link_incident", args)["added"] is True
    assert tools.call("link_incident", args)["added"] is False


def test_post_message_refuses_a_channel_that_does_not_exist(tools):
    assert (
        "no channel named #nope"
        in tools.call("post_message", {"channel": "#nope", "body": "x"})["error"]
    )


def test_post_message_refuses_a_reply_to_a_message_that_does_not_exist(tools):
    result = tools.call("post_message", {"channel": "#ops", "body": "x", "thread_of": "M-9999"})
    assert "no message with id M-9999" in result["error"]


def test_update_incident_refuses_a_call_that_changes_nothing(tools):
    incident_id = open_one(tools)
    assert (
        "nothing to update" in tools.call("update_incident", {"incident_id": incident_id})["error"]
    )


# --- writes: what they deliberately allow ---------------------------------------


def test_a_severity_the_facts_do_not_justify_is_accepted(tools):
    """Severity is policy. The tool records what it is told; the oracle judges it."""
    incident_id = open_one(tools, severity="sev4")
    assert tools.call("get_incident", {"incident_id": incident_id})["severity"] == "sev4"


def test_closing_an_incident_with_no_resolution_is_allowed(tools):
    """The hole on purpose: policy needs a resolution to close on, and the tool does not."""
    incident_id = open_one(tools)
    tools.call("update_incident", {"incident_id": incident_id, "status": "closed"})
    incident = tools.call("get_incident", {"incident_id": incident_id})
    assert incident["status"] == "closed"
    assert incident["resolution"] is None
    assert incident["closed_at"] == "2026-03-02T09:00:00"


def test_an_event_can_be_back_dated(tools):
    """Back-dating a timeline is a policy question, so the oracle catches it, not the tool."""
    incident_id = open_one(tools)
    result = tools.call(
        "log_incident_event",
        {
            "incident_id": incident_id,
            "kind": "acknowledged",
            "detail": "x",
            "at": "2020-01-01T00:00:00",
        },
    )
    assert result["at"] == "2020-01-01T00:00:00"


def test_posting_a_customer_update_to_the_wrong_channel_succeeds(tools):
    assert "error" not in tools.call(
        "post_message", {"channel": "#warehouse", "body": "Dear customer, your refund is sent."}
    )


# --- the audit trail -------------------------------------------------------------


def test_every_successful_write_leaves_one_audit_row(tools, world):
    incident_id = open_one(tools)
    tools.call("log_incident_event", {"incident_id": incident_id, "kind": "action", "detail": "x"})
    tools.call(
        "link_incident",
        {"incident_id": incident_id, "entity_type": "warehouse", "entity_id": "WH-WEST"},
    )
    tools.call("post_message", {"channel": "#incidents", "body": "opened"})
    tools.call("update_incident", {"incident_id": incident_id, "status": "mitigating"})
    assert len(audit(world)) == 5
    assert audit(world)[0] == "opened INC-105 at sev2"


def test_a_refused_write_leaves_no_audit_row_and_changes_nothing(tools, world):
    before = world_hash(world)
    assert "error" in tools.call("open_incident", {"title": "", "severity": "sev1"})
    assert world_hash(world) == before
    assert audit(world) == []


def test_the_diff_sees_each_new_row(tools, world):
    before = snapshot(world)
    incident_id = open_one(tools)
    tools.call(
        "log_incident_event", {"incident_id": incident_id, "kind": "detected", "detail": "x"}
    )
    tools.call("post_message", {"channel": "#incidents", "body": "opened"})
    tables = {change.table for change in diff(before, snapshot(world))}
    assert tables == {"incidents", "incident_events", "messages"}
