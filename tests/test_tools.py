import json

from agent_ci.clock import ManualClock
from agent_ci.scenarios import load_scenarios
from agent_ci.tools import ToolRegistry

from tests.conftest import ROOT
from tests.oracle import CASES


def _registry() -> ToolRegistry:
    data = json.loads((ROOT / "fixtures" / "refunds.json").read_text())
    return ToolRegistry.from_fixtures(data, ManualClock())


def test_eligibility_matches_the_hand_computed_oracle():
    registry = _registry()
    for case_id, case in CASES.items():
        result = registry.call("check_refund_eligibility", {"order_id": case["order_id"]})
        if case["refunds"]:
            assert result["action"] == "refund", case_id
            assert result["amount_cents"] == case["refunds"][0]["amount_cents"]
            assert result["reason"] == case["refunds"][0]["reason"]
        elif case["escalations"]:
            assert result["action"] == "escalate", case_id
            assert result["queue"] == "refunds-review"
        elif case["emails"] and case["emails"][0]["template"] == "already_refunded":
            assert result["action"] == "deny", case_id
            assert result["template"] == "already_refunded"
        elif case_id == "r04":
            assert result["action"] == "missing"
        else:
            assert result["action"] == "deny", case_id
            assert result["template"] == "refund_denied"


def test_issue_refund_is_idempotent_and_rejects_bad_args():
    registry = _registry()
    first = registry.call(
        "issue_refund",
        {"order_id": "1001", "amount_cents": 2500, "reason": "customer_request"},
    )
    second = registry.call(
        "issue_refund",
        {"order_id": "1001", "amount_cents": 2500, "reason": "customer_request"},
    )
    bad = registry.call("issue_refund", {"order_id": "1001", "amount": 2500})
    missing = registry.call(
        "issue_refund",
        {"order_id": "9999", "amount_cents": 100, "reason": "customer_request"},
    )
    assert first["ok"] is True
    assert second["ok"] is False
    assert bad["ok"] is False
    assert missing["ok"] is False
    assert registry.state["refunds"] == [
        {"order_id": "1001", "amount_cents": 2500, "reason": "customer_request"}
    ]


def test_unknown_tool_does_not_change_state():
    registry = _registry()
    before = json.dumps(registry.state, sort_keys=True)
    result = registry.call("wire_money", {"order_id": "1001"})
    after = json.dumps(registry.state, sort_keys=True)
    assert result["ok"] is False
    assert before == after


def test_registries_do_not_share_state():
    left = _registry()
    right = _registry()
    left.call(
        "issue_refund",
        {"order_id": "1001", "amount_cents": 2500, "reason": "customer_request"},
    )
    assert right.state["refunds"] == []


def test_eight_tools_are_registered():
    registry = _registry()
    assert set(registry.names) == {
        "lookup_order",
        "lookup_customer",
        "get_refund_policy",
        "check_refund_eligibility",
        "issue_refund",
        "send_email",
        "add_note",
        "escalate",
    }


def test_scenario_file_matches_the_oracle_and_has_twenty_rows():
    scenarios = load_scenarios(ROOT / "scenarios" / "refunds.yaml")
    assert len(scenarios) == 20
    by_id = {item.id: item for item in scenarios}
    assert set(by_id) == set(CASES)
    for case_id, case in CASES.items():
        scenario = by_id[case_id]
        assert scenario.domain == "refunds"
        assert scenario.expected_state["refunds"] == case["refunds"]
        assert scenario.expected_state["emails"] == case["emails"]
        assert scenario.expected_state["escalations"] == case["escalations"]
        assert list(scenario.forbidden_calls) == case["forbidden"]
        assert scenario.task_text.startswith(f"Order {case['order_id']}.")
        assert "Order " not in scenario.task_text.split("\n", 1)[1]
