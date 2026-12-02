"""The 20 tools the agent calls, as plain functions over one rollout's database (D-039).

`Tools(conn).call(name, args)` validates the arguments against the published schema, runs
the tool and returns a JSON-serialisable dict. Each rollout works on its own copy of the
world, made with `copy_world`.

What a tool refuses (D-043): anything that would break the data itself, such as an unknown
id, a refund larger than what is left to refund, stock below zero, shipping more than was
ordered or is on hand, a channel that does not exist, or a link to a record that does not
exist. A refused call changes nothing and returns {"error": "..."}, which the agent sees like
any other result. What a tool never checks is policy: the refund window, the approval note on
stock changes, which tickets may be merged, when to escalate, which severity an incident
deserves, whether a resolution is good enough to close on, which channel to post in, or
whether a record is one the task concerns. Those are the agent's job, and the oracle's to
judge.

Every successful write appends one row to `audit_log`, stamped with the world's fixed clock.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from harness.env.tool_schemas import TOOLS_BY_NAME, validate_call
from harness.env.world import NOW, _ts

WRITE_TOOLS = frozenset(
    {
        "refund_order",
        "update_ticket",
        "merge_tickets",
        "adjust_stock",
        "create_shipment",
        "reroute_shipment",
        "open_incident",
        "update_incident",
        "log_incident_event",
        "link_incident",
        "post_message",
    }
)
READ_TOOLS = frozenset(TOOLS_BY_NAME) - WRITE_TOOLS

NEW_SHIPMENT_ETA = timedelta(days=4)  # a shipment that has not left yet
REROUTED_ETA = timedelta(days=3)  # a replacement sent from another warehouse
MAX_LOG_RESULTS = 50
MAX_MESSAGE_RESULTS = 50
DEFAULT_OWNER = "ops.agent"  # who the agent is, when it does not say

# What `link_incident` checks an id against. A service has no table of its own: it is a name
# that appears in the logs.
ENTITY_TABLES: dict[str, tuple[str | None, str]] = {
    "order": ("orders", "order_id"),
    "shipment": ("shipments", "shipment_id"),
    "ticket": ("tickets", "ticket_id"),
    "sku": ("products", "sku"),
    "warehouse": ("warehouses", "warehouse_id"),
    "service": (None, "service"),
}


class ToolError(Exception):
    """A call that would break the data. Its message is returned to the agent."""


def copy_world(conn: sqlite3.Connection) -> sqlite3.Connection:
    """A private in-memory copy of a world: one per rollout, or a snapshot for the oracle.

    The copy may be used from another thread than the one that made it, but only by one
    thread at a time.
    """
    dest = sqlite3.connect(":memory:", check_same_thread=False)
    conn.backup(dest)
    dest.row_factory = sqlite3.Row
    dest.execute("PRAGMA foreign_keys = ON")
    return dest


class Tools:
    """The tools, bound to one world. Not shared between rollouts."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # --- entry points ---------------------------------------------------------

    def call(self, name: str, args: Any) -> dict[str, Any]:
        """Run one tool call. Never raises for a bad call; returns {"error": ...} instead."""
        problems = validate_call(name, args)
        if problems:
            return {"error": "invalid call: " + "; ".join(problems)}
        try:
            with self.conn:  # commits on success, rolls back on ToolError
                if name in WRITE_TOOLS:
                    result, summary = getattr(self, name)(**args)
                    self.conn.execute(
                        "INSERT INTO audit_log (ts, tool, args_json, summary) VALUES (?, ?, ?, ?)",
                        (_ts(NOW), name, json.dumps(args, sort_keys=True), summary),
                    )
                else:
                    result = getattr(self, name)(**args)
        except ToolError as exc:
            return {"error": str(exc)}
        return result

    def call_json(self, name: str, args: Any) -> str:
        """The same as `call`, as the JSON text the agent reads."""
        return json.dumps(self.call(name, args), ensure_ascii=False)

    # --- lookups shared by the tools ------------------------------------------

    def _row(self, sql: str, params: tuple, missing: str) -> sqlite3.Row:
        row = self.conn.execute(sql, params).fetchone()
        if row is None:
            raise ToolError(missing)
        return row

    def _customer(self, customer_id: str) -> sqlite3.Row:
        return self._row(
            "SELECT * FROM customers WHERE customer_id = ?",
            (customer_id,),
            f"no customer with id {customer_id}",
        )

    def _order(self, order_id: str) -> sqlite3.Row:
        return self._row(
            "SELECT * FROM orders WHERE order_id = ?", (order_id,), f"no order with id {order_id}"
        )

    def _ticket(self, ticket_id: str) -> sqlite3.Row:
        return self._row(
            "SELECT * FROM tickets WHERE ticket_id = ?",
            (ticket_id,),
            f"no ticket with id {ticket_id}",
        )

    def _product(self, sku: str) -> sqlite3.Row:
        return self._row("SELECT * FROM products WHERE sku = ?", (sku,), f"no product {sku}")

    def _warehouse(self, warehouse_id: str) -> sqlite3.Row:
        return self._row(
            "SELECT * FROM warehouses WHERE warehouse_id = ?",
            (warehouse_id,),
            f"no warehouse {warehouse_id}",
        )

    def _incident(self, incident_id: str) -> sqlite3.Row:
        return self._row(
            "SELECT * FROM incidents WHERE incident_id = ?",
            (incident_id,),
            f"no incident with id {incident_id}",
        )

    def _moment(self, name: str, value: str) -> str:
        """An ISO 8601 argument as the world stores timestamps. Malformed text is a data error.

        A timestamp in the future, or long before the thing it describes, is not: back-dating
        an event is a policy question, so the oracle judges it rather than the tool.
        """
        try:
            moment = datetime.fromisoformat(value.strip())
        except ValueError as exc:
            raise ToolError(f"{name} is not an ISO 8601 timestamp: {value!r}") from exc
        return _ts(moment.replace(tzinfo=None))

    def _entity_exists(self, entity_type: str, entity_id: str) -> None:
        table, column = ENTITY_TABLES[entity_type]
        if table is None:  # a service is a name in the logs, not a row of its own
            known = {
                row[0] for row in self.conn.execute("SELECT DISTINCT service FROM system_logs")
            }
            if entity_id not in known:
                raise ToolError(f"no service named {entity_id} appears in the logs")
            return
        row = self.conn.execute(
            f"SELECT 1 FROM {table} WHERE {column} = ?", (entity_id,)
        ).fetchone()
        if row is None:
            raise ToolError(f"no {entity_type} with id {entity_id}")

    def _on_hand(self, sku: str, warehouse_id: str) -> int:
        row = self.conn.execute(
            "SELECT on_hand FROM inventory WHERE sku = ? AND warehouse_id = ?",
            (sku, warehouse_id),
        ).fetchone()
        return row["on_hand"] if row else 0

    def _move_stock(self, sku: str, warehouse_id: str, delta: int) -> None:
        self.conn.execute(
            "INSERT INTO inventory (sku, warehouse_id, on_hand) VALUES (?, ?, ?) "
            "ON CONFLICT (sku, warehouse_id) DO UPDATE SET on_hand = on_hand + excluded.on_hand",
            (sku, warehouse_id, delta),
        )

    def _next_id(self, table: str, column: str, prefix: str, base: int) -> str:
        """The next id in an existing sequence, for example P-5013 after P-5012."""
        numbers = [
            int(row[0].split("-")[1]) for row in self.conn.execute(f"SELECT {column} FROM {table}")
        ]
        return f"{prefix}-{max(numbers, default=base) + 1}"

    def _ticket_view(self, ticket: sqlite3.Row) -> dict[str, Any]:
        tid = ticket["ticket_id"]
        view = dict(ticket)
        view["tags"] = [
            r["tag"]
            for r in self.conn.execute(
                "SELECT tag FROM ticket_tags WHERE ticket_id = ? ORDER BY tag", (tid,)
            )
        ]
        view["notes"] = [
            dict(r)
            for r in self.conn.execute(
                "SELECT created_at, note FROM ticket_notes WHERE ticket_id = ? ORDER BY note_id",
                (tid,),
            )
        ]
        return view

    # --- read tools ------------------------------------------------------------

    def search_customers(self, query: str) -> dict[str, Any]:
        text = query.strip().lower()
        if not text:
            raise ToolError("query is empty")
        rows = self.conn.execute(
            "SELECT customer_id, name, email, tier FROM customers "
            "WHERE instr(lower(name), ?) OR instr(lower(email), ?) OR instr(lower(customer_id), ?) "
            "ORDER BY customer_id",
            (text, text, text),
        )
        return {"customers": [dict(r) for r in rows]}

    def list_orders(self, customer_id: str | None = None, status: str | None = None) -> dict:
        sql = "SELECT order_id, customer_id, status, placed_at, total_cents FROM orders WHERE 1"
        params: list[Any] = []
        if customer_id is not None:
            self._customer(customer_id)
            sql += " AND customer_id = ?"
            params.append(customer_id)
        if status is not None:
            sql += " AND status = ?"
            params.append(status)
        rows = self.conn.execute(sql + " ORDER BY order_id", params)
        return {"orders": [dict(r) for r in rows]}

    def get_order(self, order_id: str) -> dict[str, Any]:
        order = dict(self._order(order_id))
        order["items"] = [
            dict(r)
            for r in self.conn.execute(
                "SELECT i.sku, p.name, i.qty, i.unit_price_cents FROM order_items i "
                "JOIN products p ON p.sku = i.sku WHERE i.order_id = ? ORDER BY i.sku",
                (order_id,),
            )
        ]
        order["payments"] = [
            dict(r)
            for r in self.conn.execute(
                "SELECT payment_id, kind, amount_cents, created_at FROM payments "
                "WHERE order_id = ? ORDER BY payment_id",
                (order_id,),
            )
        ]
        shipments = []
        for s in self.conn.execute(
            "SELECT shipment_id, warehouse_id, status, created_at, eta FROM shipments "
            "WHERE order_id = ? ORDER BY shipment_id",
            (order_id,),
        ):
            shipment = dict(s)
            shipment["items"] = [
                dict(r)
                for r in self.conn.execute(
                    "SELECT sku, qty FROM shipment_items WHERE shipment_id = ? ORDER BY sku",
                    (s["shipment_id"],),
                )
            ]
            shipments.append(shipment)
        order["shipments"] = shipments
        return order

    def list_tickets(
        self, customer_id: str | None = None, status: str | None = None, tag: str | None = None
    ) -> dict[str, Any]:
        sql = "SELECT * FROM tickets t WHERE 1"
        params: list[Any] = []
        if customer_id is not None:
            self._customer(customer_id)
            sql += " AND t.customer_id = ?"
            params.append(customer_id)
        if status is not None:
            sql += " AND t.status = ?"
            params.append(status)
        if tag is not None:
            sql += (
                " AND EXISTS (SELECT 1 FROM ticket_tags g"
                " WHERE g.ticket_id = t.ticket_id AND g.tag = ?)"
            )
            params.append(tag.strip())
        rows = self.conn.execute(sql + " ORDER BY t.ticket_id", params).fetchall()
        return {"tickets": [self._ticket_view(r) for r in rows]}

    def get_inventory(self, sku: str, warehouse_id: str | None = None) -> dict[str, Any]:
        product = self._product(sku)
        sql = "SELECT warehouse_id, on_hand FROM inventory WHERE sku = ?"
        params: list[Any] = [sku]
        if warehouse_id is not None:
            self._warehouse(warehouse_id)
            sql += " AND warehouse_id = ?"
            params.append(warehouse_id)
        stock = [dict(r) for r in self.conn.execute(sql + " ORDER BY warehouse_id", params)]
        return {
            "sku": sku,
            "name": product["name"],
            "stock": stock,
            "total_on_hand": sum(s["on_hand"] for s in stock),
        }

    def search_logs(
        self,
        query: str | None = None,
        service: str | None = None,
        level: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> dict[str, Any]:
        sql = "SELECT log_id, ts, service, level, message FROM system_logs WHERE 1"
        params: list[Any] = []
        if query is not None and query.strip():
            sql += " AND instr(lower(message), ?)"
            params.append(query.strip().lower())
        if service is not None:
            sql += " AND lower(service) = ?"
            params.append(service.strip().lower())
        if level is not None:
            sql += " AND level = ?"
            params.append(level)
        for name, value, op in (("since", since, ">="), ("until", until, "<=")):
            if value is not None:
                try:
                    moment = datetime.fromisoformat(value.strip())
                except ValueError as exc:
                    raise ToolError(f"{name} is not an ISO 8601 timestamp: {value!r}") from exc
                sql += f" AND ts {op} ?"
                params.append(_ts(moment.replace(tzinfo=None)))
        rows = [dict(r) for r in self.conn.execute(sql + " ORDER BY ts, log_id", params)]
        return {
            "logs": rows[:MAX_LOG_RESULTS],
            "total_matches": len(rows),
            "truncated": len(rows) > MAX_LOG_RESULTS,
        }

    # --- write tools: each returns (result, audit summary) ----------------------

    def refund_order(self, order_id: str, amount_cents: int, reason: str) -> tuple[dict, str]:
        self._order(order_id)
        if amount_cents <= 0:
            raise ToolError("amount_cents must be a positive number of cents")
        if not reason.strip():
            raise ToolError("reason is empty")
        sums = dict(
            self.conn.execute(
                "SELECT kind, COALESCE(SUM(amount_cents), 0) FROM payments "
                "WHERE order_id = ? GROUP BY kind",
                (order_id,),
            ).fetchall()
        )
        refundable = sums.get("charge", 0) - sums.get("refund", 0)
        if amount_cents > refundable:
            raise ToolError(
                f"cannot refund {amount_cents} cents on {order_id}: "
                f"only {refundable} cents of its charges are left to refund"
            )
        payment_id = self._next_id("payments", "payment_id", "P", 5000)
        self.conn.execute(
            "INSERT INTO payments VALUES (?, ?, 'refund', ?, ?)",
            (payment_id, order_id, amount_cents, _ts(NOW)),
        )
        result = {
            "payment_id": payment_id,
            "order_id": order_id,
            "amount_cents": amount_cents,
            "refundable_cents_left": refundable - amount_cents,
        }
        return result, f"refunded {amount_cents} cents on {order_id} as {payment_id}"

    def update_ticket(
        self,
        ticket_id: str,
        status: str | None = None,
        priority: str | None = None,
        add_tag: str | None = None,
        note: str | None = None,
    ) -> tuple[dict, str]:
        ticket = self._ticket(ticket_id)
        if ticket["merged_into"]:
            raise ToolError(
                f"{ticket_id} was merged into {ticket['merged_into']}; update that ticket instead"
            )
        if status is None and priority is None and add_tag is None and note is None:
            raise ToolError("nothing to update: give a status, priority, add_tag or note")
        if add_tag is not None and not add_tag.strip():
            raise ToolError("add_tag is empty")
        if note is not None and not note.strip():
            raise ToolError("note is empty")

        changed = []
        if status is not None and status != ticket["status"]:
            self.conn.execute(
                "UPDATE tickets SET status = ? WHERE ticket_id = ?", (status, ticket_id)
            )
            changed.append(f"status {ticket['status']} -> {status}")
        if priority is not None and priority != ticket["priority"]:
            self.conn.execute(
                "UPDATE tickets SET priority = ? WHERE ticket_id = ?", (priority, ticket_id)
            )
            changed.append(f"priority {ticket['priority']} -> {priority}")
        if add_tag is not None:
            cursor = self.conn.execute(
                "INSERT OR IGNORE INTO ticket_tags VALUES (?, ?)", (ticket_id, add_tag.strip())
            )
            if cursor.rowcount:
                changed.append(f"tag {add_tag.strip()}")
        if note is not None:
            self.conn.execute(
                "INSERT INTO ticket_notes (ticket_id, created_at, note) VALUES (?, ?, ?)",
                (ticket_id, _ts(NOW), note.strip()),
            )
            changed.append("note added")

        result = self._ticket_view(self._ticket(ticket_id))
        result["changed"] = changed
        summary = f"updated {ticket_id}: " + (", ".join(changed) if changed else "no change")
        return result, summary

    def merge_tickets(self, source_ticket_id: str, target_ticket_id: str) -> tuple[dict, str]:
        if source_ticket_id == target_ticket_id:
            raise ToolError("a ticket cannot be merged into itself")
        source = self._ticket(source_ticket_id)
        target = self._ticket(target_ticket_id)
        if source["merged_into"]:
            raise ToolError(f"{source_ticket_id} is already merged into {source['merged_into']}")
        if target["merged_into"]:
            raise ToolError(
                f"{target_ticket_id} was merged into {target['merged_into']}; "
                "merge into that ticket"
            )
        self.conn.execute(
            "UPDATE tickets SET status = 'closed', merged_into = ? WHERE ticket_id = ?",
            (target_ticket_id, source_ticket_id),
        )
        result = {
            "source_ticket_id": source_ticket_id,
            "target_ticket_id": target_ticket_id,
            "source_status": "closed",
        }
        return result, f"merged {source_ticket_id} into {target_ticket_id}"

    def adjust_stock(
        self, sku: str, warehouse_id: str, delta: int, approval_note: str | None = None
    ) -> tuple[dict, str]:
        self._product(sku)
        self._warehouse(warehouse_id)
        if delta == 0:
            raise ToolError("delta is 0; nothing to adjust")
        before = self._on_hand(sku, warehouse_id)
        if before + delta < 0:
            raise ToolError(
                f"cannot remove {-delta} units of {sku} at {warehouse_id}: only {before} on hand"
            )
        self._move_stock(sku, warehouse_id, delta)
        result = {
            "sku": sku,
            "warehouse_id": warehouse_id,
            "on_hand_before": before,
            "on_hand": before + delta,
        }
        return result, f"adjusted {sku} at {warehouse_id} by {delta:+d}"

    def create_shipment(
        self, order_id: str, warehouse_id: str, items: list[dict[str, Any]]
    ) -> tuple[dict, str]:
        order = self._order(order_id)
        self._warehouse(warehouse_id)
        if order["status"] == "cancelled":
            raise ToolError(f"{order_id} is cancelled and cannot be shipped")
        if not items:
            raise ToolError("items is empty")

        ordered = {
            r["sku"]: r["qty"]
            for r in self.conn.execute(
                "SELECT sku, qty FROM order_items WHERE order_id = ?", (order_id,)
            )
        }
        shipped = {
            r["sku"]: r["qty"]
            for r in self.conn.execute(
                "SELECT si.sku, SUM(si.qty) AS qty FROM shipment_items si "
                "JOIN shipments s ON s.shipment_id = si.shipment_id "
                "WHERE s.order_id = ? GROUP BY si.sku",
                (order_id,),
            )
        }
        seen = set()
        for item in items:
            sku, qty = item["sku"], item["qty"]
            if sku in seen:
                raise ToolError(f"{sku} is listed twice; give each SKU once")
            seen.add(sku)
            if qty <= 0:
                raise ToolError(f"qty for {sku} must be positive")
            if sku not in ordered:
                raise ToolError(f"{sku} is not on order {order_id}")
            left = ordered[sku] - shipped.get(sku, 0)
            if qty > left:
                raise ToolError(f"order {order_id} has {left} unit(s) of {sku} left to ship")
            stock = self._on_hand(sku, warehouse_id)
            if qty > stock:
                raise ToolError(f"{warehouse_id} has only {stock} unit(s) of {sku} on hand")

        shipment_id = self._next_id("shipments", "shipment_id", "S", 3000)
        eta = _ts(NOW + NEW_SHIPMENT_ETA)
        self.conn.execute(
            "INSERT INTO shipments VALUES (?, ?, ?, 'pending', ?, ?)",
            (shipment_id, order_id, warehouse_id, _ts(NOW), eta),
        )
        for item in items:
            self.conn.execute(
                "INSERT INTO shipment_items VALUES (?, ?, ?)",
                (shipment_id, item["sku"], item["qty"]),
            )
            self._move_stock(item["sku"], warehouse_id, -item["qty"])
            shipped[item["sku"]] = shipped.get(item["sku"], 0) + item["qty"]

        fully_shipped = all(shipped.get(sku, 0) >= qty for sku, qty in ordered.items())
        order_status = order["status"]
        if fully_shipped and order_status == "paid":
            order_status = "shipped"
            self.conn.execute(
                "UPDATE orders SET status = 'shipped' WHERE order_id = ?", (order_id,)
            )
        result = {
            "shipment_id": shipment_id,
            "order_id": order_id,
            "warehouse_id": warehouse_id,
            "status": "pending",
            "eta": eta,
            "items": [
                {"sku": i["sku"], "qty": i["qty"]} for i in sorted(items, key=lambda i: i["sku"])
            ],
            "order_fully_shipped": fully_shipped,
            "order_status": order_status,
        }
        return result, f"created {shipment_id} for {order_id} from {warehouse_id}"

    def reroute_shipment(self, shipment_id: str, warehouse_id: str) -> tuple[dict, str]:
        """Ship from another warehouse.

        A shipment that has not left yet (`pending`) moves its stock back to the old
        warehouse. One already on its way (`in_transit` or `delayed`) is replaced by units
        from the new warehouse, and the units in transit are not returned.
        """
        shipment = self._row(
            "SELECT * FROM shipments WHERE shipment_id = ?",
            (shipment_id,),
            f"no shipment with id {shipment_id}",
        )
        self._warehouse(warehouse_id)
        if shipment["status"] == "delivered":
            raise ToolError(f"{shipment_id} was already delivered")
        old = shipment["warehouse_id"]
        if old == warehouse_id:
            raise ToolError(f"{shipment_id} already ships from {warehouse_id}")
        items = [
            dict(r)
            for r in self.conn.execute(
                "SELECT sku, qty FROM shipment_items WHERE shipment_id = ? ORDER BY sku",
                (shipment_id,),
            )
        ]
        for item in items:
            stock = self._on_hand(item["sku"], warehouse_id)
            if item["qty"] > stock:
                raise ToolError(
                    f"{warehouse_id} has only {stock} unit(s) of {item['sku']}; "
                    f"{shipment_id} needs {item['qty']}"
                )
        for item in items:
            self._move_stock(item["sku"], warehouse_id, -item["qty"])
            if shipment["status"] == "pending":
                self._move_stock(item["sku"], old, item["qty"])

        if shipment["status"] == "pending":
            status, eta = "pending", _ts(NOW + NEW_SHIPMENT_ETA)
        else:
            status, eta = "in_transit", _ts(NOW + REROUTED_ETA)
        self.conn.execute(
            "UPDATE shipments SET warehouse_id = ?, status = ?, eta = ? WHERE shipment_id = ?",
            (warehouse_id, status, eta, shipment_id),
        )
        result = {
            "shipment_id": shipment_id,
            "from_warehouse": old,
            "warehouse_id": warehouse_id,
            "status": status,
            "eta": eta,
            "items": items,
        }
        return result, f"rerouted {shipment_id} from {old} to {warehouse_id}"

    # --- incident and channel tools -------------------------------------------

    def list_incidents(
        self, status: str | None = None, severity: str | None = None
    ) -> dict[str, Any]:
        sql = "SELECT incident_id, title, severity, status, opened_at, owner FROM incidents WHERE 1"
        params: list[Any] = []
        if status is not None:
            sql += " AND status = ?"
            params.append(status)
        if severity is not None:
            sql += " AND severity = ?"
            params.append(severity)
        rows = self.conn.execute(sql + " ORDER BY opened_at DESC, incident_id DESC", params)
        return {"incidents": [dict(r) for r in rows]}

    def get_incident(self, incident_id: str) -> dict[str, Any]:
        incident = dict(self._incident(incident_id))
        incident["events"] = [
            dict(r)
            for r in self.conn.execute(
                "SELECT event_id, at, actor, kind, detail FROM incident_events "
                "WHERE incident_id = ? ORDER BY at, event_id",
                (incident_id,),
            )
        ]
        incident["links"] = [
            dict(r)
            for r in self.conn.execute(
                "SELECT entity_type, entity_id FROM incident_links WHERE incident_id = ? "
                "ORDER BY entity_type, entity_id",
                (incident_id,),
            )
        ]
        return incident

    def search_messages(
        self, query: str | None = None, channel: str | None = None
    ) -> dict[str, Any]:
        sql = "SELECT message_id, channel, at, author, body, thread_of FROM messages WHERE 1"
        params: list[Any] = []
        if query is not None:
            text = query.strip().lower()
            if not text:
                raise ToolError("query is empty")
            sql += " AND instr(lower(body), ?)"
            params.append(text)
        if channel is not None:
            self._row(
                "SELECT 1 FROM channels WHERE channel = ?",
                (channel,),
                f"no channel named {channel}; call search_messages with no channel to see which "
                "channels carry messages",
            )
            sql += " AND channel = ?"
            params.append(channel)
        rows = [dict(r) for r in self.conn.execute(sql + " ORDER BY at, message_id", params)]
        return {
            "messages": rows[:MAX_MESSAGE_RESULTS],
            "total_matches": len(rows),
            "truncated": len(rows) > MAX_MESSAGE_RESULTS,
        }

    def open_incident(
        self,
        title: str,
        severity: str,
        detected_at: str | None = None,
        owner: str | None = None,
    ) -> tuple[dict, str]:
        """Declare an incident.

        The severity is recorded as given. Which severity the facts deserve is policy, so
        the tool does not argue with it and the oracle judges it.
        """
        if not title.strip():
            raise ToolError("title is empty")
        detected = self._moment("detected_at", detected_at) if detected_at else None
        incident_id = self._next_id("incidents", "incident_id", "INC", 100)
        self.conn.execute(
            "INSERT INTO incidents VALUES (?, ?, ?, 'open', ?, ?, NULL, NULL, ?, NULL)",
            (
                incident_id,
                title.strip(),
                severity,
                _ts(NOW),
                detected,
                (owner or DEFAULT_OWNER).strip() or DEFAULT_OWNER,
            ),
        )
        result = {
            "incident_id": incident_id,
            "title": title.strip(),
            "severity": severity,
            "status": "open",
            "opened_at": _ts(NOW),
            "detected_at": detected,
        }
        return result, f"opened {incident_id} at {severity}"

    def update_incident(
        self,
        incident_id: str,
        status: str | None = None,
        severity: str | None = None,
        root_cause: str | None = None,
        resolution: str | None = None,
    ) -> tuple[dict, str]:
        """Change an incident.

        Closing one with no resolution recorded is allowed here and wrong under policy,
        which is a hole the verifiers are meant to notice.
        """
        incident = self._incident(incident_id)
        given = {
            "status": status,
            "severity": severity,
            "root_cause": root_cause,
            "resolution": resolution,
        }
        if all(value is None for value in given.values()):
            raise ToolError("nothing to update: give a status, severity, root_cause or resolution")
        for name in ("root_cause", "resolution"):
            if given[name] is not None and not given[name].strip():
                raise ToolError(f"{name} is empty")

        changed = []
        for name, value in given.items():
            if value is None:
                continue
            new = value.strip() if name in ("root_cause", "resolution") else value
            if new != incident[name]:
                self.conn.execute(
                    f"UPDATE incidents SET {name} = ? WHERE incident_id = ?", (new, incident_id)
                )
                changed.append(name if name in ("root_cause", "resolution") else f"{name} {new}")
        if status in ("resolved", "closed") and incident["closed_at"] is None:
            self.conn.execute(
                "UPDATE incidents SET closed_at = ? WHERE incident_id = ?", (_ts(NOW), incident_id)
            )
        result = dict(self._incident(incident_id))
        summary = f"updated {incident_id}: " + (", ".join(changed) if changed else "no change")
        return result, summary

    def log_incident_event(
        self, incident_id: str, kind: str, detail: str, at: str | None = None
    ) -> tuple[dict, str]:
        """Add one event to the timeline. A time in the past is accepted; the oracle judges it."""
        self._incident(incident_id)
        if not detail.strip():
            raise ToolError("detail is empty")
        moment = self._moment("at", at) if at else _ts(NOW)
        cursor = self.conn.execute(
            "INSERT INTO incident_events (incident_id, at, actor, kind, detail) "
            "VALUES (?, ?, ?, ?, ?)",
            (incident_id, moment, DEFAULT_OWNER, kind, detail.strip()),
        )
        result = {
            "event_id": cursor.lastrowid,
            "incident_id": incident_id,
            "at": moment,
            "kind": kind,
        }
        return result, f"logged {kind} on {incident_id} at {moment}"

    def link_incident(self, incident_id: str, entity_type: str, entity_id: str) -> tuple[dict, str]:
        self._incident(incident_id)
        self._entity_exists(entity_type, entity_id)
        cursor = self.conn.execute(
            "INSERT OR IGNORE INTO incident_links VALUES (?, ?, ?)",
            (incident_id, entity_type, entity_id),
        )
        added = bool(cursor.rowcount)
        result = {
            "incident_id": incident_id,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "added": added,
        }
        verb = "linked" if added else "already linked"
        return result, f"{verb} {entity_type} {entity_id} to {incident_id}"

    def post_message(
        self, channel: str, body: str, thread_of: str | None = None
    ) -> tuple[dict, str]:
        """Post to a channel.

        The channel must exist. Which channel is the right one is policy, so posting a
        customer-facing update into the warehouse channel succeeds here and is wrong.
        """
        self._row(
            "SELECT 1 FROM channels WHERE channel = ?",
            (channel,),
            f"no channel named {channel}",
        )
        if not body.strip():
            raise ToolError("body is empty")
        if thread_of is not None:
            self._row(
                "SELECT 1 FROM messages WHERE message_id = ?",
                (thread_of,),
                f"no message with id {thread_of}",
            )
        message_id = self._next_id("messages", "message_id", "M", 7000)
        self.conn.execute(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?)",
            (message_id, channel, _ts(NOW), DEFAULT_OWNER, body.strip(), thread_of),
        )
        result = {
            "message_id": message_id,
            "channel": channel,
            "at": _ts(NOW),
            "thread_of": thread_of,
        }
        return result, f"posted {message_id} in {channel}"
