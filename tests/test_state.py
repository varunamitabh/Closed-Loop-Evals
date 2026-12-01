"""Snapshots, the row-level diff, and the rules that say which changes a task allows."""

from harness.env.state import LOG_TABLES, PRIMARY_KEYS, Change, Rule, diff, snapshot, unpermitted
from harness.env.tools import Tools, copy_world
from harness.env.world import make_world, table_names


def test_the_snapshot_covers_every_table():
    conn = make_world(0)
    assert set(PRIMARY_KEYS) == set(table_names(conn))
    taken = snapshot(conn)
    assert set(taken) == set(PRIMARY_KEYS)
    assert len(taken["orders"]) == conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]


def test_no_changes_means_an_empty_diff():
    conn = make_world(0)
    assert diff(snapshot(conn), snapshot(conn)) == []


def test_diff_reports_inserts_updates_and_deletes():
    conn = copy_world(make_world(0))
    before = snapshot(conn)
    conn.execute("UPDATE tickets SET priority = 'urgent' WHERE ticket_id = 'T-2001'")
    conn.execute("INSERT INTO ticket_tags VALUES ('T-2002', 'brand-new-tag')")
    conn.execute("DELETE FROM system_logs WHERE log_id = (SELECT MIN(log_id) FROM system_logs)")
    conn.commit()

    changes = {(c.table, c.kind): c for c in diff(before, snapshot(conn))}
    assert changes[("tickets", "update")].columns == ("priority",)
    assert changes[("tickets", "update")].key == ("T-2001",)
    assert changes[("ticket_tags", "insert")].key == ("T-2002", "brand-new-tag")
    assert ("system_logs", "delete") in changes


def test_the_audit_log_is_not_a_change_unless_asked_for():
    conn = copy_world(make_world(0))
    before = snapshot(conn)
    Tools(conn).call("adjust_stock", {"sku": "SKU-0001", "warehouse_id": "WH-EAST", "delta": 1})
    after = snapshot(conn)
    assert "audit_log" in LOG_TABLES
    assert [c.table for c in diff(before, after)] == ["inventory"]
    assert "audit_log" in [c.table for c in diff(before, after, include_logs=True)]


def test_a_rule_allows_only_what_it_names():
    change = Change("payments", ("P-1",), "insert", {"order_id": "O-9", "kind": "refund"})
    assert Rule("payments", kinds=("insert",), where={"order_id": "O-9"}).allows(change)
    assert not Rule("payments", kinds=("insert",), where={"order_id": "O-8"}).allows(change)
    assert not Rule("payments", kinds=("update",), where={"order_id": "O-9"}).allows(change)
    assert not Rule("tickets", kinds=("insert",)).allows(change)


def test_a_column_limited_rule_rejects_other_columns():
    rule = Rule("tickets", kinds=("update",), columns=("status",))
    assert rule.allows(Change("tickets", ("T-1",), "update", {}, ("status",)))
    assert not rule.allows(Change("tickets", ("T-1",), "update", {}, ("status", "merged_into")))


def test_unpermitted_returns_what_no_rule_allows():
    changes = [
        Change("payments", ("P-1",), "insert", {"order_id": "O-9", "kind": "refund"}),
        Change("tickets", ("T-7",), "update", {"ticket_id": "T-7"}, ("status",)),
    ]
    rules = (Rule("payments", kinds=("insert",), where={"order_id": "O-9"}),)
    assert [c.table for c in unpermitted(changes, rules)] == ["tickets"]
    assert unpermitted(changes, rules + (Rule("tickets", kinds=("update",)),)) == []
