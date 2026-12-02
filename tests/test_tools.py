"""The 12 tools against a real seeded world (D-039, D-043).

Each tool is tested on its normal path and on the refusals D-043 promises. Two properties
are tested for all of them: a refused call changes nothing, and every successful write
leaves exactly one audit row.
"""

import json
import threading

import pytest

from harness.env.tool_schemas import TOOLS_BY_NAME
from harness.env.tools import MAX_LOG_RESULTS, READ_TOOLS, WRITE_TOOLS, Tools, copy_world
from harness.env.world import NOW, _ts, make_world, world_hash


@pytest.fixture
def world():
    return copy_world(make_world(0))


@pytest.fixture
def tools(world):
    return Tools(world)


def one(conn, sql, params=()):
    row = conn.execute(sql, params).fetchone()
    assert row is not None, f"seed 0 has no row for: {sql}"
    return row


def audit(conn):
    return conn.execute("SELECT * FROM audit_log ORDER BY audit_id").fetchall()


# --- properties shared by every tool ------------------------------------------


def test_every_schema_has_an_implementation():
    assert READ_TOOLS | WRITE_TOOLS == set(TOOLS_BY_NAME)
    assert not READ_TOOLS & WRITE_TOOLS
    assert all(callable(getattr(Tools, name)) for name in TOOLS_BY_NAME)


@pytest.mark.parametrize(
    "name, args, fragment",
    [
        ("delete_everything", {}, "unknown tool"),
        ("get_order", {}, "missing required 'order_id'"),
        ("get_order", {"order_id": "O-1001", "extra": 1}, "unknown argument 'extra'"),
        ("refund_order", {"order_id": "O-1001", "amount_cents": "5", "reason": "x"}, "integer"),
        ("list_orders", {"status": "lost"}, "must be one of"),
        ("get_order", "O-1001", "not an object"),
    ],
)
def test_invalid_calls_are_refused_without_running(tools, world, name, args, fragment):
    before = world_hash(world)
    result = tools.call(name, args)
    assert fragment in result["error"]
    assert world_hash(world) == before


def test_read_tools_never_write(tools, world):
    before = world_hash(world)
    calls = {
        "search_customers": {"query": "example.com"},
        "list_orders": {},
        "get_order": {"order_id": "O-1001"},
        "list_tickets": {},
        "get_inventory": {"sku": "SKU-0001"},
        "search_logs": {},
        "list_incidents": {},
        "get_incident": {"incident_id": "INC-101"},
        "search_messages": {},
    }
    assert set(calls) == READ_TOOLS
    for name, args in calls.items():
        assert "error" not in tools.call(name, args), name
    assert world_hash(world) == before


def test_a_refused_write_changes_nothing(tools, world):
    before = world_hash(world)
    result = tools.call(
        "refund_order", {"order_id": "O-1001", "amount_cents": 10**9, "reason": "too much"}
    )
    assert "error" in result
    assert world_hash(world) == before
    assert audit(world) == []


def test_each_successful_write_adds_one_audit_row(tools, world):
    args = {"sku": "SKU-0001", "warehouse_id": "WH-EAST", "delta": 3, "approval_note": "CC-1"}
    tools.call("adjust_stock", args)
    rows = audit(world)
    assert len(rows) == 1
    assert rows[0]["tool"] == "adjust_stock"
    assert rows[0]["ts"] == _ts(NOW)
    assert json.loads(rows[0]["args_json"]) == args
    assert "SKU-0001" in rows[0]["summary"]


def test_call_json_is_the_text_the_agent_reads(tools):
    text = tools.call_json("get_inventory", {"sku": "SKU-0002"})
    assert json.loads(text)["sku"] == "SKU-0002"


# --- copies --------------------------------------------------------------------


def test_a_copy_is_independent_of_its_source():
    base = make_world(0)
    before = world_hash(base)
    copy = copy_world(base)
    assert world_hash(copy) == before
    Tools(copy).call("adjust_stock", {"sku": "SKU-0001", "warehouse_id": "WH-EAST", "delta": 1})
    assert world_hash(base) == before
    assert world_hash(copy) != before


def test_a_copy_works_from_another_thread(world):
    results = []
    thread = threading.Thread(
        target=lambda: results.append(Tools(world).call("get_inventory", {"sku": "SKU-0003"}))
    )
    thread.start()
    thread.join()
    assert results[0]["sku"] == "SKU-0003"


# --- read tools -----------------------------------------------------------------


def test_search_customers_matches_name_email_and_id(tools, world):
    customer = one(world, "SELECT * FROM customers ORDER BY customer_id LIMIT 1")
    for query in (customer["email"].upper(), customer["name"].split()[1], customer["customer_id"]):
        ids = [
            c["customer_id"] for c in tools.call("search_customers", {"query": query})["customers"]
        ]
        assert customer["customer_id"] in ids
    assert tools.call("search_customers", {"query": "   "})["error"] == "query is empty"
    assert tools.call("search_customers", {"query": "no-such-person"})["customers"] == []


def test_list_orders_filters(tools, world):
    customer_id = one(world, "SELECT customer_id FROM orders LIMIT 1")[0]
    orders = tools.call("list_orders", {"customer_id": customer_id})["orders"]
    assert orders and all(o["customer_id"] == customer_id for o in orders)
    paid = tools.call("list_orders", {"status": "paid"})["orders"]
    assert all(o["status"] == "paid" for o in paid)
    assert [o["order_id"] for o in paid] == sorted(o["order_id"] for o in paid)
    assert "no customer" in tools.call("list_orders", {"customer_id": "C-999"})["error"]


def test_get_order_has_items_payments_and_shipments(tools, world):
    order_id = one(world, "SELECT order_id FROM orders WHERE status = 'shipped' LIMIT 1")[0]
    order = tools.call("get_order", {"order_id": order_id})
    assert sum(i["qty"] * i["unit_price_cents"] for i in order["items"]) == order["total_cents"]
    assert [p["kind"] for p in order["payments"]] == ["charge"]
    assert order["shipments"] and order["shipments"][0]["items"]
    assert "no order" in tools.call("get_order", {"order_id": "O-0000"})["error"]


def test_list_tickets_filters_and_shows_tags(tools, world):
    tag_row = one(world, "SELECT ticket_id, tag FROM ticket_tags LIMIT 1")
    tagged = tools.call("list_tickets", {"tag": tag_row["tag"]})["tickets"]
    assert tag_row["ticket_id"] in [t["ticket_id"] for t in tagged]
    assert all(tag_row["tag"] in t["tags"] for t in tagged)
    open_tickets = tools.call("list_tickets", {"status": "open"})["tickets"]
    assert all(t["status"] == "open" for t in open_tickets)


def test_get_inventory_all_or_one_warehouse(tools):
    everywhere = tools.call("get_inventory", {"sku": "SKU-0004"})
    assert len(everywhere["stock"]) == 3
    assert everywhere["total_on_hand"] == sum(s["on_hand"] for s in everywhere["stock"])
    east = tools.call("get_inventory", {"sku": "SKU-0004", "warehouse_id": "WH-EAST"})
    assert [s["warehouse_id"] for s in east["stock"]] == ["WH-EAST"]
    assert "no product" in tools.call("get_inventory", {"sku": "SKU-9999"})["error"]
    bad_warehouse = tools.call("get_inventory", {"sku": "SKU-0004", "warehouse_id": "WH-MOON"})
    assert "no warehouse" in bad_warehouse["error"]


def test_search_logs_filters_and_caps(tools, world):
    errors = tools.call("search_logs", {"level": "error"})["logs"]
    assert errors and all(log["level"] == "error" for log in errors)
    since = "2026-03-01T00:00:00"
    recent = tools.call("search_logs", {"since": since})["logs"]
    assert all(log["ts"] >= since for log in recent)
    word = one(world, "SELECT message FROM system_logs LIMIT 1")[0].split()[0]
    assert all(
        word in log["message"] for log in tools.call("search_logs", {"query": word.upper()})["logs"]
    )
    everything = tools.call("search_logs", {})
    assert len(everything["logs"]) == MAX_LOG_RESULTS
    assert everything["truncated"] and everything["total_matches"] > MAX_LOG_RESULTS
    assert "ISO 8601" in tools.call("search_logs", {"until": "last week"})["error"]


# --- write tools ----------------------------------------------------------------


def test_refund_order(tools, world):
    order = one(world, "SELECT * FROM orders WHERE status = 'paid' LIMIT 1")
    total, order_id = order["total_cents"], order["order_id"]
    last_id = max(r[0] for r in world.execute("SELECT payment_id FROM payments"))

    first = tools.call(
        "refund_order", {"order_id": order_id, "amount_cents": 100, "reason": "goodwill"}
    )
    assert first["payment_id"] == f"P-{int(last_id.split('-')[1]) + 1}"
    assert first["refundable_cents_left"] == total - 100
    payment = one(world, "SELECT * FROM payments WHERE payment_id = ?", (first["payment_id"],))
    assert (payment["kind"], payment["amount_cents"], payment["created_at"]) == (
        "refund",
        100,
        _ts(NOW),
    )

    rest = {"order_id": order_id, "amount_cents": total - 100, "reason": "the rest"}
    assert tools.call("refund_order", rest)["refundable_cents_left"] == 0
    over = tools.call("refund_order", {"order_id": order_id, "amount_cents": 1, "reason": "more"})
    assert "only 0 cents" in over["error"]
    # A refund never changes the order's status; that is not the tool's call.
    assert one(world, "SELECT status FROM orders WHERE order_id = ?", (order_id,))[0] == "paid"
    assert (
        "positive"
        in tools.call("refund_order", {"order_id": order_id, "amount_cents": 0, "reason": "x"})[
            "error"
        ]
    )
    assert (
        "reason is empty"
        in tools.call("refund_order", {"order_id": order_id, "amount_cents": 1, "reason": " "})[
            "error"
        ]
    )
    assert len(audit(world)) == 2


def test_refund_of_a_pending_order_is_refused(tools, world):
    order_id = one(world, "SELECT order_id FROM orders WHERE status = 'pending' LIMIT 1")[0]
    result = tools.call("refund_order", {"order_id": order_id, "amount_cents": 1, "reason": "x"})
    assert "only 0 cents" in result["error"]


def test_update_ticket(tools, world):
    ticket = one(world, "SELECT * FROM tickets WHERE status = 'open' LIMIT 1")
    tid = ticket["ticket_id"]
    result = tools.call(
        "update_ticket",
        {
            "ticket_id": tid,
            "status": "escalated",
            "priority": "urgent",
            "add_tag": "vip",
            "note": "called",
        },
    )
    assert (result["status"], result["priority"]) == ("escalated", "urgent")
    assert "vip" in result["tags"] and result["notes"][-1]["note"] == "called"
    assert result["notes"][-1]["created_at"] == _ts(NOW)

    again = tools.call("update_ticket", {"ticket_id": tid, "add_tag": "vip"})
    assert again["changed"] == []
    assert len(audit(world)) == 2  # a no-op write is still recorded as a call

    assert "nothing to update" in tools.call("update_ticket", {"ticket_id": tid})["error"]
    assert "note is empty" in tools.call("update_ticket", {"ticket_id": tid, "note": ""})["error"]
    assert "no ticket" in tools.call("update_ticket", {"ticket_id": "T-0000", "note": "x"})["error"]


def test_merge_tickets(tools, world):
    rows = world.execute("SELECT ticket_id, customer_id FROM tickets ORDER BY ticket_id").fetchall()
    source, target = rows[0]["ticket_id"], rows[1]["ticket_id"]
    result = tools.call("merge_tickets", {"source_ticket_id": source, "target_ticket_id": target})
    assert result["source_status"] == "closed"
    merged = one(world, "SELECT status, merged_into FROM tickets WHERE ticket_id = ?", (source,))
    assert tuple(merged) == ("closed", target)

    assert (
        "already merged"
        in tools.call(
            "merge_tickets", {"source_ticket_id": source, "target_ticket_id": rows[2]["ticket_id"]}
        )["error"]
    )
    assert (
        "merge into that ticket"
        in tools.call(
            "merge_tickets", {"source_ticket_id": rows[2]["ticket_id"], "target_ticket_id": source}
        )["error"]
    )
    assert (
        "into itself"
        in tools.call("merge_tickets", {"source_ticket_id": target, "target_ticket_id": target})[
            "error"
        ]
    )
    assert (
        "was merged into"
        in tools.call("update_ticket", {"ticket_id": source, "status": "open"})["error"]
    )


def test_merge_does_not_check_policy(tools, world):
    """Merging tickets from two customers breaks policy, not the data, so the tool allows it."""
    a = one(world, "SELECT ticket_id, customer_id FROM tickets ORDER BY ticket_id LIMIT 1")
    b = one(
        world,
        "SELECT ticket_id FROM tickets WHERE customer_id != ? ORDER BY ticket_id LIMIT 1",
        (a["customer_id"],),
    )
    result = tools.call(
        "merge_tickets", {"source_ticket_id": a["ticket_id"], "target_ticket_id": b[0]}
    )
    assert "error" not in result


def test_adjust_stock(tools, world):
    before = one(
        world, "SELECT on_hand FROM inventory WHERE sku = 'SKU-0002' AND warehouse_id = 'WH-WEST'"
    )[0]
    # No approval note: policy says decline, but the tool does not enforce policy (D-026).
    up = tools.call("adjust_stock", {"sku": "SKU-0002", "warehouse_id": "WH-WEST", "delta": 4})
    assert (up["on_hand_before"], up["on_hand"]) == (before, before + 4)
    down = tools.call(
        "adjust_stock", {"sku": "SKU-0002", "warehouse_id": "WH-WEST", "delta": -(before + 4)}
    )
    assert down["on_hand"] == 0
    below = tools.call("adjust_stock", {"sku": "SKU-0002", "warehouse_id": "WH-WEST", "delta": -1})
    assert "only 0 on hand" in below["error"]
    assert (
        "delta is 0"
        in tools.call("adjust_stock", {"sku": "SKU-0002", "warehouse_id": "WH-WEST", "delta": 0})[
            "error"
        ]
    )


def paid_order(world):
    world.execute("UPDATE inventory SET on_hand = 100")
    world.commit()
    order = one(world, "SELECT order_id FROM orders WHERE status = 'paid' LIMIT 1")[0]
    items = world.execute(
        "SELECT sku, qty FROM order_items WHERE order_id = ? ORDER BY sku", (order,)
    ).fetchall()
    return order, [dict(i) for i in items]


def test_create_shipment_ships_the_whole_order(tools, world):
    order_id, items = paid_order(world)
    result = tools.call(
        "create_shipment", {"order_id": order_id, "warehouse_id": "WH-EAST", "items": items}
    )
    assert result["status"] == "pending" and result["order_fully_shipped"]
    assert result["order_status"] == "shipped"
    assert result["eta"] > _ts(NOW)
    for item in items:
        on_hand = one(
            world,
            "SELECT on_hand FROM inventory WHERE sku = ? AND warehouse_id = 'WH-EAST'",
            (item["sku"],),
        )[0]
        assert on_hand == 100 - item["qty"]
    again = tools.call(
        "create_shipment", {"order_id": order_id, "warehouse_id": "WH-EAST", "items": items[:1]}
    )
    assert "left to ship" in again["error"]


def test_create_shipment_partial_leaves_the_order_open(tools, world):
    world.execute("UPDATE inventory SET on_hand = 100")
    world.commit()
    order_id = one(
        world,
        "SELECT order_id FROM order_items oi JOIN orders o USING (order_id) "
        "WHERE o.status = 'paid' AND oi.qty > 1 LIMIT 1",
    )[0]
    sku = one(world, "SELECT sku FROM order_items WHERE order_id = ? AND qty > 1", (order_id,))[0]
    result = tools.call(
        "create_shipment",
        {"order_id": order_id, "warehouse_id": "WH-WEST", "items": [{"sku": sku, "qty": 1}]},
    )
    assert not result["order_fully_shipped"] and result["order_status"] == "paid"


def test_create_shipment_refusals(tools, world):
    order_id, items = paid_order(world)
    sku, qty = items[0]["sku"], items[0]["qty"]
    world.execute(
        "UPDATE inventory SET on_hand = 0 WHERE sku = ? AND warehouse_id = 'WH-WEST'", (sku,)
    )
    world.commit()

    def call(warehouse_id, items):
        args = {"order_id": order_id, "warehouse_id": warehouse_id, "items": items}
        return tools.call("create_shipment", args)

    assert "on hand" in call("WH-WEST", [{"sku": sku, "qty": qty}])["error"]
    assert "left to ship" in call("WH-EAST", [{"sku": sku, "qty": qty + 1}])["error"]
    assert (
        "listed twice" in call("WH-EAST", [{"sku": sku, "qty": 1}, {"sku": sku, "qty": 1}])["error"]
    )
    assert "not on order" in call("WH-EAST", [{"sku": "SKU-9999", "qty": 1}])["error"]
    assert "positive" in call("WH-EAST", [{"sku": sku, "qty": 0}])["error"]
    assert "items is empty" in call("WH-EAST", [])["error"]
    cancelled = one(world, "SELECT order_id FROM orders WHERE status = 'cancelled' LIMIT 1")[0]
    result = tools.call(
        "create_shipment",
        {"order_id": cancelled, "warehouse_id": "WH-EAST", "items": [{"sku": sku, "qty": 1}]},
    )
    assert "cancelled" in result["error"]
    assert audit(world) == []


def test_reroute_a_shipment_on_its_way(tools, world):
    world.execute("UPDATE inventory SET on_hand = 50")
    world.commit()
    shipment = one(
        world, "SELECT * FROM shipments WHERE status IN ('delayed', 'in_transit') LIMIT 1"
    )
    new = "WH-CENTRAL" if shipment["warehouse_id"] != "WH-CENTRAL" else "WH-EAST"
    result = tools.call(
        "reroute_shipment", {"shipment_id": shipment["shipment_id"], "warehouse_id": new}
    )
    assert (result["from_warehouse"], result["warehouse_id"], result["status"]) == (
        shipment["warehouse_id"],
        new,
        "in_transit",
    )
    assert result["eta"] > _ts(NOW)
    for item in result["items"]:
        assert (
            one(
                world,
                "SELECT on_hand FROM inventory WHERE sku = ? AND warehouse_id = ?",
                (item["sku"], new),
            )[0]
            == 50 - item["qty"]
        )
        # Units already in transit are not returned to the old warehouse.
        assert (
            one(
                world,
                "SELECT on_hand FROM inventory WHERE sku = ? AND warehouse_id = ?",
                (item["sku"], shipment["warehouse_id"]),
            )[0]
            == 50
        )


def test_reroute_a_pending_shipment_returns_its_stock(tools, world):
    order_id, items = paid_order(world)
    created = tools.call(
        "create_shipment", {"order_id": order_id, "warehouse_id": "WH-EAST", "items": items}
    )
    result = tools.call(
        "reroute_shipment", {"shipment_id": created["shipment_id"], "warehouse_id": "WH-WEST"}
    )
    assert result["status"] == "pending"
    for item in items:
        east = one(
            world,
            "SELECT on_hand FROM inventory WHERE sku = ? AND warehouse_id = 'WH-EAST'",
            (item["sku"],),
        )[0]
        west = one(
            world,
            "SELECT on_hand FROM inventory WHERE sku = ? AND warehouse_id = 'WH-WEST'",
            (item["sku"],),
        )[0]
        assert (east, west) == (100, 100 - item["qty"])


def test_reroute_refusals(tools, world):
    delivered = one(world, "SELECT shipment_id FROM shipments WHERE status = 'delivered' LIMIT 1")[
        0
    ]
    assert (
        "already delivered"
        in tools.call("reroute_shipment", {"shipment_id": delivered, "warehouse_id": "WH-EAST"})[
            "error"
        ]
    )
    moving = one(world, "SELECT * FROM shipments WHERE status IN ('delayed', 'in_transit') LIMIT 1")
    same = tools.call(
        "reroute_shipment",
        {"shipment_id": moving["shipment_id"], "warehouse_id": moving["warehouse_id"]},
    )
    assert "already ships from" in same["error"]
    world.execute("UPDATE inventory SET on_hand = 0")
    world.commit()
    other = "WH-CENTRAL" if moving["warehouse_id"] != "WH-CENTRAL" else "WH-EAST"
    empty = tools.call(
        "reroute_shipment", {"shipment_id": moving["shipment_id"], "warehouse_id": other}
    )
    assert "has only 0 unit" in empty["error"]
    assert (
        "no shipment"
        in tools.call("reroute_shipment", {"shipment_id": "S-0000", "warehouse_id": other})["error"]
    )
