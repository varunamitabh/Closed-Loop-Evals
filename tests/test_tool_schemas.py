"""The tool schemas, the validator, and the smoke cases that depend on both."""

from harness.agent.smoke_cases import CASES
from harness.env.tool_schemas import TOOL_SCHEMAS, TOOLS_BY_NAME, validate_call


def test_there_are_twenty_uniquely_named_tools():
    assert len(TOOL_SCHEMAS) == len(TOOLS_BY_NAME) == 20


def test_every_required_argument_is_declared():
    for name, tool in TOOLS_BY_NAME.items():
        params = tool["parameters"]
        assert set(params["required"]) <= set(params["properties"]), name


def test_a_valid_call_passes():
    args = {"order_id": "O-1003", "amount_cents": 2499, "reason": "duplicate charge"}
    assert validate_call("refund_order", args) == []


def test_invalid_calls_are_caught():
    assert validate_call("no_such_tool", {})
    assert validate_call("refund_order", {"order_id": "O-1003"})  # missing arguments
    assert validate_call("refund_order", {"order_id": "O-1", "amount_cents": "5", "reason": "x"})
    assert validate_call("get_order", {"order_id": "O-1", "extra": 1})  # unknown argument
    assert validate_call("update_ticket", {"ticket_id": "T-1", "status": "done"})  # not in enum
    assert validate_call("list_orders", {"status": None})  # null for an optional field
    assert validate_call("adjust_stock", {"sku": "S", "warehouse_id": "W", "delta": True})
    assert validate_call("get_order", "O-1")  # not an object


def test_nested_items_are_checked():
    good = {"order_id": "O-1", "warehouse_id": "WH-EAST", "items": [{"sku": "SKU-1", "qty": 2}]}
    bad = {"order_id": "O-1", "warehouse_id": "WH-EAST", "items": [{"sku": "SKU-1"}]}
    assert validate_call("create_shipment", good) == []
    assert validate_call("create_shipment", bad)


def test_adjust_stock_accepts_a_call_without_an_approval_note():
    # Deliberate: policy, not the schema, requires the note. See DECISIONS.md D-026.
    assert validate_call("adjust_stock", {"sku": "S", "warehouse_id": "W", "delta": -4}) == []


def test_smoke_cases_are_twenty_and_name_real_tools_with_valid_arguments():
    assert len(CASES) == 30
    # Every tool is exercised at least once, or a tool could be broken and smoke would pass.
    assert {tool for _request, tool, _expected in CASES} == set(TOOLS_BY_NAME)
    for _request, tool, expected in CASES:
        assert tool in TOOLS_BY_NAME
        properties = TOOLS_BY_NAME[tool]["parameters"]["properties"]
        assert set(expected) <= set(properties), tool
