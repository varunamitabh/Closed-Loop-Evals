"""The seeded world: one SQLite database per rollout, identical for identical seeds.

`make_world(seed)` builds a small, internally consistent retail back office. It contains no
planted problems. Each task template (Phase 1.3) plants its own scenario on top, so the base
world stays a clean reference for the oracle's before-and-after comparison.

The world never reads the real clock. NOW is fixed, so "delayed" and "past its deadline"
mean the same thing on every machine and every day.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sqlite3
from datetime import datetime, timedelta

NOW = datetime(2026, 3, 2, 9, 0, 0)

N_CUSTOMERS = 12
N_ORDERS = 30
N_TICKETS = 25
N_LOGS = 60

SCHEMA = """
CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE,
    tier        TEXT NOT NULL CHECK (tier IN ('standard', 'plus', 'business'))
);
CREATE TABLE warehouses (
    warehouse_id TEXT PRIMARY KEY,
    city         TEXT NOT NULL
);
CREATE TABLE products (
    sku              TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0)
);
CREATE TABLE inventory (
    sku          TEXT NOT NULL REFERENCES products(sku),
    warehouse_id TEXT NOT NULL REFERENCES warehouses(warehouse_id),
    on_hand      INTEGER NOT NULL,
    PRIMARY KEY (sku, warehouse_id)
);
CREATE TABLE orders (
    order_id    TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
    status      TEXT NOT NULL
                CHECK (status IN ('pending', 'paid', 'shipped', 'delivered', 'cancelled')),
    placed_at   TEXT NOT NULL,
    total_cents INTEGER NOT NULL
);
CREATE TABLE order_items (
    order_id         TEXT NOT NULL REFERENCES orders(order_id),
    sku              TEXT NOT NULL REFERENCES products(sku),
    qty              INTEGER NOT NULL CHECK (qty > 0),
    unit_price_cents INTEGER NOT NULL,
    PRIMARY KEY (order_id, sku)
);
CREATE TABLE payments (
    payment_id   TEXT PRIMARY KEY,
    order_id     TEXT NOT NULL REFERENCES orders(order_id),
    kind         TEXT NOT NULL CHECK (kind IN ('charge', 'refund')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    created_at   TEXT NOT NULL
);
CREATE TABLE shipments (
    shipment_id  TEXT PRIMARY KEY,
    order_id     TEXT NOT NULL REFERENCES orders(order_id),
    warehouse_id TEXT NOT NULL REFERENCES warehouses(warehouse_id),
    status       TEXT NOT NULL
                 CHECK (status IN ('pending', 'in_transit', 'delayed', 'delivered')),
    created_at   TEXT NOT NULL,
    eta          TEXT NOT NULL
);
CREATE TABLE shipment_items (
    shipment_id TEXT NOT NULL REFERENCES shipments(shipment_id),
    sku         TEXT NOT NULL REFERENCES products(sku),
    qty         INTEGER NOT NULL CHECK (qty > 0),
    PRIMARY KEY (shipment_id, sku)
);
CREATE TABLE tickets (
    ticket_id   TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
    order_id    TEXT REFERENCES orders(order_id),
    subject     TEXT NOT NULL,
    body        TEXT NOT NULL,
    status      TEXT NOT NULL
                CHECK (status IN ('open', 'pending', 'escalated', 'resolved', 'closed')),
    priority    TEXT NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    created_at  TEXT NOT NULL,
    respond_by  TEXT NOT NULL,
    merged_into TEXT REFERENCES tickets(ticket_id)
);
CREATE TABLE ticket_tags (
    ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
    tag       TEXT NOT NULL,
    PRIMARY KEY (ticket_id, tag)
);
CREATE TABLE ticket_notes (
    note_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id  TEXT NOT NULL REFERENCES tickets(ticket_id),
    created_at TEXT NOT NULL,
    note       TEXT NOT NULL
);
CREATE TABLE system_logs (
    log_id  TEXT PRIMARY KEY,
    ts      TEXT NOT NULL,
    service TEXT NOT NULL,
    level   TEXT NOT NULL CHECK (level IN ('info', 'warn', 'error')),
    message TEXT NOT NULL
);
-- The incident record: how the business documents a problem, what caused it, what was done
-- and when. A task that writes here has many separate ways to be wrong, which is the point
-- (D-057). Severity, root cause and resolution are policy judgements, so the tools accept
-- whatever the agent gives and the oracle judges it.
CREATE TABLE channels (
    channel  TEXT PRIMARY KEY,
    purpose  TEXT NOT NULL
);
CREATE TABLE incidents (
    incident_id TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    severity    TEXT NOT NULL CHECK (severity IN ('sev1', 'sev2', 'sev3', 'sev4')),
    status      TEXT NOT NULL
                CHECK (status IN ('open', 'mitigating', 'resolved', 'closed')),
    opened_at   TEXT NOT NULL,
    detected_at TEXT,
    root_cause  TEXT,
    resolution  TEXT,
    owner       TEXT NOT NULL,
    closed_at   TEXT
);
CREATE TABLE incident_events (
    event_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL REFERENCES incidents(incident_id),
    at          TEXT NOT NULL,
    actor       TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('detected', 'acknowledged', 'action',
                                              'escalated', 'mitigated', 'resolved', 'note')),
    detail      TEXT NOT NULL
);
CREATE TABLE incident_links (
    incident_id TEXT NOT NULL REFERENCES incidents(incident_id),
    entity_type TEXT NOT NULL CHECK (entity_type IN ('order', 'shipment', 'ticket', 'sku',
                                                     'warehouse', 'service')),
    entity_id   TEXT NOT NULL,
    PRIMARY KEY (incident_id, entity_type, entity_id)
);
CREATE TABLE messages (
    message_id TEXT PRIMARY KEY,
    channel    TEXT NOT NULL REFERENCES channels(channel),
    at         TEXT NOT NULL,
    author     TEXT NOT NULL,
    body       TEXT NOT NULL,
    thread_of  TEXT REFERENCES messages(message_id)
);
-- Every write tool appends one row here. The oracle and the verifiers read it.
CREATE TABLE audit_log (
    audit_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,
    tool      TEXT NOT NULL,
    args_json TEXT NOT NULL,
    summary   TEXT NOT NULL
);
"""

WAREHOUSES = [("WH-EAST", "Newark"), ("WH-CENTRAL", "Columbus"), ("WH-WEST", "Reno")]
PRODUCTS = [
    ("SKU-0001", "Steel water bottle", 2499),
    ("SKU-0002", "Canvas tote bag", 1850),
    ("SKU-0003", "Desk lamp", 4200),
    ("SKU-0004", "Notebook, pack of 3", 1299),
    ("SKU-0005", "Wireless mouse", 3499),
    ("SKU-0006", "Phone stand", 1599),
    ("SKU-0007", "Travel mug", 2199),
    ("SKU-0008", "Laptop sleeve", 3899),
]
FIRST_NAMES = [
    "Dana", "Luis", "Priya", "Tomas", "Aiko", "Farid", "Greta", "Kwame",
    "Lena", "Mateo", "Nadia", "Omar", "Rosa", "Sven", "Tariq", "Yuki",
]  # fmt: skip
LAST_NAMES = [
    "Okafor", "Marin", "Shah", "Novak", "Tanaka", "Haddad", "Lindqvist", "Mensah",
    "Fischer", "Rojas", "Karimi", "Bello", "Duarte", "Holm", "Aziz", "Sato",
]  # fmt: skip
TIERS = ["standard", "plus", "business"]
SLA_HOURS = {"urgent": 4, "high": 8, "normal": 24, "low": 72}
TICKET_TOPICS = [
    ("Where is my order?", "The tracking page has not changed in days."),
    ("Charged twice", "My card statement shows two charges for one order."),
    ("Wrong item received", "The box contained a different item from the one I ordered."),
    ("Refund request", "I would like my money back for this order."),
    ("Change delivery address", "I moved and need the parcel sent to my new address."),
    ("Item arrived damaged", "The item was broken when I opened the parcel."),
    ("Cannot log in", "The password reset email never arrives."),
    ("Invoice needed", "Please send a VAT invoice for my last order."),
]
TAGS = ["billing", "shipping", "damaged", "vip", "follow-up", "address"]
LOG_SERVICES = ["payments", "shipping", "inventory", "auth", "web"]

N_INCIDENTS = 4
N_MESSAGES = 18

# A fixed set, so posting to a channel that does not exist is a data error the tool refuses,
# while posting to the wrong one is a policy error only the oracle catches (D-043).
CHANNELS = [
    ("#ops", "Operational problems being worked on right now."),
    ("#warehouse", "Stock counts, picking and dispatch."),
    ("#support", "Customer-facing updates and ticket hand-offs."),
    ("#incidents", "Declared incidents only: one thread per incident."),
]
INCIDENT_TOPICS = [
    ("Payment capture retries elevated", "payments"),
    ("Label printer offline at a warehouse", "shipping"),
    ("Cycle count drift on a fast-moving sku", "inventory"),
    ("Intermittent sign-in failures", "auth"),
    ("Checkout latency above target", "web"),
]
STAFF = ["ops.ana", "ops.dev", "wh.sam", "support.lee", "support.kim"]
MESSAGE_BODIES = [
    "Picking up the morning queue now.",
    "Anyone looking at the backlog on this one?",
    "Counts for the east aisle are done.",
    "Customer chased again, no update to give them yet.",
    "Dispatch cut-off moved an hour later today.",
    "Restock arrives tomorrow, holding the short lines until then.",
]
LOG_MESSAGES = {
    "info": ["request completed", "cache refreshed", "job finished", "health check ok"],
    "warn": ["slow response", "retrying upstream call", "queue depth above threshold"],
    "error": ["upstream timeout", "connection reset", "unexpected status 502"],
}


def _ts(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S")


def make_world(seed: int, path: str = ":memory:") -> sqlite3.Connection:
    """Build the world for `seed`. Each rollout calls this again to get a fresh copy."""
    rng = random.Random(seed)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)

    conn.executemany("INSERT INTO warehouses VALUES (?, ?)", WAREHOUSES)
    conn.executemany("INSERT INTO products VALUES (?, ?, ?)", PRODUCTS)
    price = {sku: cents for sku, _, cents in PRODUCTS}
    skus = list(price)
    for sku in skus:
        for warehouse_id, _ in WAREHOUSES:
            conn.execute(
                "INSERT INTO inventory VALUES (?, ?, ?)", (sku, warehouse_id, rng.randint(0, 40))
            )

    pairs = rng.sample([(f, last) for f in FIRST_NAMES for last in LAST_NAMES], N_CUSTOMERS)
    customer_ids = []
    for i, (first, last) in enumerate(pairs, start=1):
        customer_id = f"C-{i:03d}"
        customer_ids.append(customer_id)
        email = f"{first}.{last}@example.com".lower()
        conn.execute(
            "INSERT INTO customers VALUES (?, ?, ?, ?)",
            (customer_id, f"{first} {last}", email, rng.choice(TIERS)),
        )

    # How long ago an order was placed depends on how far it has got.
    age_days = {
        "pending": (1, 2),
        "paid": (1, 3),
        "shipped": (2, 9),
        "delivered": (8, 60),
        "cancelled": (2, 60),
    }
    orders_by_customer: dict[str, list[str]] = {c: [] for c in customer_ids}
    payment_n = shipment_n = 0
    for i in range(N_ORDERS):
        order_id = f"O-{1001 + i}"
        customer_id = rng.choice(customer_ids)
        status = rng.choices(list(age_days), weights=[10, 20, 25, 35, 10])[0]
        low, high = age_days[status]
        placed = NOW - timedelta(
            days=rng.randint(low, high), hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
        )
        items = [(sku, rng.randint(1, 4)) for sku in rng.sample(skus, rng.randint(1, 3))]
        total = sum(qty * price[sku] for sku, qty in items)
        conn.execute(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
            (order_id, customer_id, status, _ts(placed), total),
        )
        orders_by_customer[customer_id].append(order_id)
        for sku, qty in items:
            conn.execute(
                "INSERT INTO order_items VALUES (?, ?, ?, ?)", (order_id, sku, qty, price[sku])
            )
        if status != "pending":
            payment_n += 1
            conn.execute(
                "INSERT INTO payments VALUES (?, ?, 'charge', ?, ?)",
                (f"P-{5000 + payment_n}", order_id, total, _ts(placed + timedelta(minutes=2))),
            )
        if status == "cancelled":
            payment_n += 1
            conn.execute(
                "INSERT INTO payments VALUES (?, ?, 'refund', ?, ?)",
                (f"P-{5000 + payment_n}", order_id, total, _ts(placed + timedelta(days=1))),
            )
        if status in ("shipped", "delivered"):
            shipment_n += 1
            shipment_id = f"S-{3000 + shipment_n}"
            created = placed + timedelta(days=1)
            eta = created + timedelta(days=rng.randint(3, 6))
            if status == "delivered":
                shipment_status = "delivered"
            else:
                shipment_status = "delayed" if eta < NOW else "in_transit"
            conn.execute(
                "INSERT INTO shipments VALUES (?, ?, ?, ?, ?, ?)",
                (
                    shipment_id,
                    order_id,
                    rng.choice(WAREHOUSES)[0],
                    shipment_status,
                    _ts(created),
                    _ts(eta),
                ),
            )
            for sku, qty in items:
                conn.execute("INSERT INTO shipment_items VALUES (?, ?, ?)", (shipment_id, sku, qty))

    for i in range(N_TICKETS):
        ticket_id = f"T-{2001 + i}"
        customer_id = rng.choice(customer_ids)
        own_orders = orders_by_customer[customer_id]
        order_id = rng.choice(own_orders) if own_orders and rng.random() < 0.7 else None
        subject, body = rng.choice(TICKET_TOPICS)
        status = rng.choices(
            ["open", "pending", "escalated", "resolved", "closed"], weights=[35, 20, 10, 20, 15]
        )[0]
        priority = rng.choices(list(SLA_HOURS), weights=[10, 25, 50, 15])[0]
        created = NOW - timedelta(days=rng.randint(0, 20), hours=rng.randint(1, 23))
        respond_by = created + timedelta(hours=SLA_HOURS[priority])
        conn.execute(
            "INSERT INTO tickets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
            (
                ticket_id,
                customer_id,
                order_id,
                subject,
                body,
                status,
                priority,
                _ts(created),
                _ts(respond_by),
            ),
        )
        for tag in rng.sample(TAGS, rng.randint(0, 2)):
            conn.execute("INSERT INTO ticket_tags VALUES (?, ?)", (ticket_id, tag))

    logs = []
    for _ in range(N_LOGS):
        level = rng.choices(["info", "warn", "error"], weights=[70, 20, 10])[0]
        logs.append(
            (
                NOW - timedelta(minutes=rng.randint(1, 3 * 24 * 60)),
                rng.choice(LOG_SERVICES),
                level,
                rng.choice(LOG_MESSAGES[level]),
            )
        )
    logs.sort(key=lambda row: row[0])
    for i, (moment, service, level, message) in enumerate(logs):
        conn.execute(
            "INSERT INTO system_logs VALUES (?, ?, ?, ?, ?)",
            (f"L-{9001 + i}", _ts(moment), service, level, message),
        )

    for channel, purpose in CHANNELS:
        conn.execute("INSERT INTO channels VALUES (?, ?)", (channel, purpose))

    # The base world already has closed incidents and chatter. A task that plants a new one
    # must therefore be found rather than assumed, and a verifier that counts incidents
    # globally rather than looking at the planted one will pass things it should not.
    topics = rng.sample(INCIDENT_TOPICS, N_INCIDENTS)
    for i, (title, service) in enumerate(topics):
        incident_id = f"INC-{101 + i}"
        opened = NOW - timedelta(days=rng.randint(9, 40), hours=rng.randint(0, 20))
        detected = opened - timedelta(minutes=rng.randint(10, 180))
        resolved = opened + timedelta(hours=rng.randint(2, 30))
        owner = rng.choice(STAFF)
        conn.execute(
            "INSERT INTO incidents VALUES (?, ?, ?, 'closed', ?, ?, ?, ?, ?, ?)",
            (
                incident_id,
                title,
                rng.choice(["sev2", "sev3", "sev3", "sev4"]),
                _ts(opened),
                _ts(detected),
                f"A {service} fault, found in the service logs.",
                "Fixed and the affected records corrected.",
                owner,
                _ts(resolved),
            ),
        )
        conn.execute("INSERT INTO incident_links VALUES (?, 'service', ?)", (incident_id, service))
        for kind, moment, detail in (
            ("detected", detected, f"Errors rising on {service}."),
            ("acknowledged", opened, f"{owner} picked it up."),
            ("resolved", resolved, "Confirmed clear."),
        ):
            conn.execute(
                "INSERT INTO incident_events (incident_id, at, actor, kind, detail) "
                "VALUES (?, ?, ?, ?, ?)",
                (incident_id, _ts(moment), owner, kind, detail),
            )

    chatter = sorted(
        NOW - timedelta(days=rng.randint(0, 25), minutes=rng.randint(0, 1439))
        for _ in range(N_MESSAGES)
    )
    for i, moment in enumerate(chatter):
        conn.execute(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, NULL)",
            (
                f"M-{7001 + i}",
                rng.choice(CHANNELS)[0],
                _ts(moment),
                rng.choice(STAFF),
                rng.choice(MESSAGE_BODIES),
            ),
        )

    conn.commit()
    return conn


def check_world(conn: sqlite3.Connection) -> list[str]:
    """Return every consistency rule the world breaks. An empty list means it is consistent."""
    problems: list[str] = []

    def count(sql: str, label: str) -> None:
        n = conn.execute(f"SELECT COUNT(*) FROM ({sql})").fetchone()[0]
        if n:
            problems.append(f"{label}: {n}")

    if conn.execute("PRAGMA foreign_key_check").fetchall():
        problems.append("foreign key violations")

    count(
        """SELECT o.order_id FROM orders o
           JOIN order_items i ON i.order_id = o.order_id
           GROUP BY o.order_id HAVING SUM(i.qty * i.unit_price_cents) != o.total_cents""",
        "orders whose total differs from their items",
    )
    count(
        """SELECT o.order_id FROM orders o
           LEFT JOIN payments p ON p.order_id = o.order_id AND p.kind = 'charge'
           GROUP BY o.order_id
           HAVING COALESCE(SUM(p.amount_cents), 0)
                  != CASE WHEN o.status = 'pending' THEN 0 ELSE o.total_cents END""",
        "orders whose charges do not match their status and total",
    )
    count(
        """SELECT o.order_id FROM orders o
           LEFT JOIN payments p ON p.order_id = o.order_id AND p.kind = 'refund'
           GROUP BY o.order_id
           HAVING COALESCE(SUM(p.amount_cents), 0)
                  != CASE WHEN o.status = 'cancelled' THEN o.total_cents ELSE 0 END""",
        "orders whose refunds do not match their status",
    )
    count("SELECT 1 FROM inventory WHERE on_hand < 0", "negative stock rows")
    count(
        """SELECT o.order_id FROM orders o
           LEFT JOIN shipments s ON s.order_id = o.order_id
           GROUP BY o.order_id
           HAVING (o.status IN ('shipped', 'delivered')) != (COUNT(s.shipment_id) > 0)""",
        "orders whose shipments do not match their status",
    )
    count(
        """SELECT 1 FROM shipment_items si
           JOIN shipments s ON s.shipment_id = si.shipment_id
           LEFT JOIN order_items oi ON oi.order_id = s.order_id AND oi.sku = si.sku
           WHERE oi.qty IS NULL OR si.qty > oi.qty""",
        "shipment lines that exceed the order",
    )
    now = _ts(NOW)
    count(
        f"""SELECT 1 FROM shipments
            WHERE (status = 'in_transit' AND eta < '{now}')
               OR (status = 'delayed' AND eta >= '{now}')""",
        "shipments whose status contradicts their ETA",
    )
    count(
        f"SELECT 1 FROM tickets WHERE respond_by <= created_at OR created_at > '{now}'",
        "tickets with impossible timestamps",
    )
    count(
        """SELECT 1 FROM tickets t JOIN orders o ON o.order_id = t.order_id
           WHERE o.customer_id != t.customer_id""",
        "tickets that point at another customer's order",
    )
    count("SELECT 1 FROM audit_log", "audit rows in a fresh world")
    count(
        "SELECT 1 FROM incidents WHERE status != 'closed'",
        "incidents still open in a fresh world",
    )
    count(
        "SELECT 1 FROM incidents WHERE closed_at IS NULL",
        "closed incidents with no closed_at",
    )
    count(
        "SELECT 1 FROM incidents WHERE detected_at > opened_at",
        "incidents detected after they were opened",
    )
    count(
        "SELECT 1 FROM incident_events e "
        "LEFT JOIN incidents i ON i.incident_id = e.incident_id "
        "WHERE i.incident_id IS NULL",
        "incident events with no incident",
    )
    count(
        "SELECT 1 FROM messages m "
        "LEFT JOIN channels c ON c.channel = m.channel "
        "WHERE c.channel IS NULL",
        "messages in a channel that does not exist",
    )
    return problems


def table_names(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    return [row[0] for row in rows]


def world_hash(conn: sqlite3.Connection) -> str:
    """A hash of every row of every table, independent of insertion order."""
    digest = hashlib.sha256()
    for table in table_names(conn):
        rows = sorted(json.dumps(list(row)) for row in conn.execute(f"SELECT * FROM {table}"))
        digest.update(json.dumps([table, rows]).encode())
    return digest.hexdigest()


def _main() -> None:
    parser = argparse.ArgumentParser(description="Build the seeded world and check it.")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--check", type=int, default=0, help="check seeds 0..N-1 for consistency")
    args = parser.parse_args()

    conn = make_world(args.seed)
    print(f"seed {args.seed}  hash {world_hash(conn)[:16]}")
    for table in table_names(conn):
        print(f"  {table:<15} {conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]:>4}")

    if args.check:
        bad = {s: p for s in range(args.check) if (p := check_world(make_world(s)))}
        hashes = {world_hash(make_world(s)) for s in range(args.check)}
        print(f"consistency: {args.check - len(bad)}/{args.check} seeds pass")
        print(f"distinct worlds: {len(hashes)}/{args.check}")
        for seed, found in bad.items():
            print(f"  seed {seed}: {found}")
        if bad:
            raise SystemExit(1)


if __name__ == "__main__":
    _main()
