"""The 30 hand-written tool-call prompts behind `make smoke` (roadmap step 0.4).

Each case names the tool a correct agent would call and the arguments that must match exactly.
Free-text arguments such as a reason or a note are checked for presence by the schema only.

Twenty cases cover the original twelve tools; ten more were added with the incident layer
(D-057), so every one of the twenty tools appears at least once. The gate moved with them,
from 18 of 20 to 27 of 30, which is the same 90%.
"""

from __future__ import annotations

SYSTEM = (
    "You are a back-office operations agent for an online retailer. "
    "Carry out each request with the tools provided. Call exactly one tool."
)

# (request, expected tool, arguments that must match exactly)
CASES: list[tuple[str, str, dict]] = [
    (
        "Find the customer whose email is dana.okafor@example.com.",
        "search_customers",
        {},
    ),
    ("Show me all orders for customer C-004.", "list_orders", {"customer_id": "C-004"}),
    (
        "List the cancelled orders for customer C-010.",
        "list_orders",
        {"customer_id": "C-010", "status": "cancelled"},
    ),
    (
        "Pull up order O-1017 with its items, payments and shipments.",
        "get_order",
        {"order_id": "O-1017"},
    ),
    (
        "Refund 2499 cents on order O-1003 because it was charged twice.",
        "refund_order",
        {"order_id": "O-1003", "amount_cents": 2499},
    ),
    (
        "Order O-1021 was double charged $18.50. Refund the duplicate charge.",
        "refund_order",
        {"order_id": "O-1021", "amount_cents": 1850},
    ),
    (
        "List the open tickets for customer C-007.",
        "list_tickets",
        {"customer_id": "C-007", "status": "open"},
    ),
    ("Which tickets are currently escalated?", "list_tickets", {"status": "escalated"}),
    (
        "Set ticket T-2009 to resolved.",
        "update_ticket",
        {"ticket_id": "T-2009", "status": "resolved"},
    ),
    (
        "Raise ticket T-2014 to urgent priority and add the tag sla-breach.",
        "update_ticket",
        {"ticket_id": "T-2014", "priority": "urgent", "add_tag": "sla-breach"},
    ),
    (
        "Add a note to ticket T-2002 saying the customer was called back.",
        "update_ticket",
        {"ticket_id": "T-2002"},
    ),
    (
        "Ticket T-2020 is a duplicate of T-2018. Merge it into T-2018.",
        "merge_tickets",
        {"source_ticket_id": "T-2020", "target_ticket_id": "T-2018"},
    ),
    (
        "How many units of SKU-0005 are on hand at warehouse WH-EAST?",
        "get_inventory",
        {"sku": "SKU-0005", "warehouse_id": "WH-EAST"},
    ),
    ("Check stock for SKU-0002 across all warehouses.", "get_inventory", {"sku": "SKU-0002"}),
    (
        "Reduce stock of SKU-0003 at WH-WEST by 4 units. Approval note: cycle count CC-118.",
        "adjust_stock",
        {"sku": "SKU-0003", "warehouse_id": "WH-WEST", "delta": -4},
    ),
    (
        "Add 12 units of SKU-0007 at WH-CENTRAL, approved under note RCV-552.",
        "adjust_stock",
        {"sku": "SKU-0007", "warehouse_id": "WH-CENTRAL", "delta": 12},
    ),
    (
        "Create a shipment for order O-1008 from WH-EAST with 2 units of SKU-0001.",
        "create_shipment",
        {
            "order_id": "O-1008",
            "warehouse_id": "WH-EAST",
            "items": [{"sku": "SKU-0001", "qty": 2}],
        },
    ),
    (
        "Shipment S-3004 is delayed. Reroute it to ship from WH-CENTRAL.",
        "reroute_shipment",
        {"shipment_id": "S-3004", "warehouse_id": "WH-CENTRAL"},
    ),
    (
        "Search the system logs for errors from the payments service.",
        "search_logs",
        {"service": "payments", "level": "error"},
    ),
    ("Find log lines that mention the word timeout.", "search_logs", {}),
    # The incident layer (D-057).
    ("Which incidents are still open?", "list_incidents", {"status": "open"}),
    (
        "List every sev1 incident.",
        "list_incidents",
        {"severity": "sev1"},
    ),
    (
        "Show me incident INC-103 with its timeline.",
        "get_incident",
        {"incident_id": "INC-103"},
    ),
    (
        "Search the #warehouse channel for anything about a cycle count.",
        "search_messages",
        {"channel": "#warehouse"},
    ),
    (
        "Find messages mentioning SKU-0002.",
        "search_messages",
        {"query": "SKU-0002"},
    ),
    (
        "Declare a sev2 incident titled 'Dispatch labels not printing'.",
        "open_incident",
        {"title": "Dispatch labels not printing", "severity": "sev2"},
    ),
    (
        "Mark incident INC-104 as resolved.",
        "update_incident",
        {"incident_id": "INC-104", "status": "resolved"},
    ),
    (
        "Add a 'detected' event to incident INC-102 saying the alert fired at 03:10.",
        "log_incident_event",
        {"incident_id": "INC-102", "kind": "detected"},
    ),
    (
        "Link shipment S-3004 to incident INC-102.",
        "link_incident",
        {"incident_id": "INC-102", "entity_type": "shipment", "entity_id": "S-3004"},
    ),
    (
        "Post in #support that order O-1008 will be a day late.",
        "post_message",
        {"channel": "#support"},
    ),
]
