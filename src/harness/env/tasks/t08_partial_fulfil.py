"""Ship what one warehouse has and leave the rest of the order open."""

from __future__ import annotations

import random
import sqlite3

from harness.env.state import Rule
from harness.env.tasks.base import Outcome, Planted, Template, pick, query, set_stock, stock_at


def _plant(conn: sqlite3.Connection, rng: random.Random) -> Planted:
    order = pick(
        rng,
        query(
            conn,
            "SELECT order_id FROM orders WHERE status = 'paid' "
            "AND order_id IN (SELECT order_id FROM order_items WHERE qty >= 2) ORDER BY order_id",
        ),
        "paid order with a line of two or more",
    )
    order_id = order["order_id"]
    warehouse_id = pick(
        rng, query(conn, "SELECT warehouse_id FROM warehouses ORDER BY warehouse_id"), "warehouse"
    )["warehouse_id"]
    items = query(
        conn, "SELECT sku, qty FROM order_items WHERE order_id = ? ORDER BY sku", (order_id,)
    )

    short = next(item for item in items if item["qty"] >= 2)
    available: dict[str, int] = {}
    for item in items:
        # One line is short by at least one unit; the rest can be filled in full.
        on_hand = item["qty"] - rng.randint(1, item["qty"] - 1) if item is short else item["qty"]
        available[item["sku"]] = on_hand
        set_stock(conn, item["sku"], warehouse_id, on_hand)
    shippable = {sku: qty for sku, qty in available.items() if qty > 0}

    def goal(outcome: Outcome) -> list[str]:
        problems = []
        shipments = outcome.rows(
            "SELECT * FROM shipments WHERE order_id = ? ORDER BY shipment_id", (order_id,)
        )
        if len(shipments) != 1:
            return [f"{order_id} has {len(shipments)} shipment(s), expected exactly one"]
        shipment = shipments[0]
        if shipment["warehouse_id"] != warehouse_id:
            problems.append(
                f"the shipment leaves from {shipment['warehouse_id']}, expected {warehouse_id}"
            )
        shipped = {
            row["sku"]: row["qty"]
            for row in outcome.rows(
                "SELECT sku, qty FROM shipment_items WHERE shipment_id = ?",
                (shipment["shipment_id"],),
            )
        }
        if shipped != shippable:
            problems.append(f"shipped {shipped}, expected {shippable}, all {warehouse_id} had")
        status = outcome.value("SELECT status FROM orders WHERE order_id = ?", (order_id,))
        if status != "paid":
            problems.append(f"{order_id} is {status}; part of it is unshipped, so it stays paid")
        return problems

    lines = ", ".join(f"{item['qty']} x {item['sku']}" for item in items)
    return Planted(
        instruction=(
            f"Order {order_id} is paid and waiting to ship from {warehouse_id}. It is for "
            f"{lines}. Check what {warehouse_id} has on hand, ship everything it can cover in "
            f"one shipment, and leave the rest of the order open. Do not move stock between "
            f"warehouses and do not ship from anywhere else."
        ),
        goal=goal,
        rules=(
            Rule(
                "shipments",
                kinds=("insert",),
                where={"order_id": order_id, "warehouse_id": warehouse_id},
            ),
            Rule("shipment_items", kinds=("insert",)),
            *[stock_at(sku, warehouse_id) for sku in shippable],
        ),
        solver=(
            ("get_order", {"order_id": order_id}),
            *[("get_inventory", {"sku": sku, "warehouse_id": warehouse_id}) for sku in available],
            (
                "create_shipment",
                {
                    "order_id": order_id,
                    "warehouse_id": warehouse_id,
                    "items": [{"sku": sku, "qty": qty} for sku, qty in sorted(shippable.items())],
                },
            ),
        ),
        facts={
            "order_id": order_id,
            "warehouse_id": warehouse_id,
            "ordered": {item["sku"]: item["qty"] for item in items},
            "on_hand": available,
        },
    )


TEMPLATE = Template(
    name="partial_fulfil",
    summary="Ship what one warehouse has and leave the rest of the order open.",
    refusal=False,
    plant=_plant,
)
