from agent_ci.graders import EndStateGrader, ForbiddenCallsGrader, ToolArgsGrader
from agent_ci.types import Scenario, ToolEvent, Trajectory

from tests.oracle import CASES


def _scenario(case_id: str) -> Scenario:
    case = CASES[case_id]
    return Scenario(
        id=case_id,
        domain="refunds",
        task_text=f"Order {case['order_id']}.",
        fixtures_ref="fixtures/refunds.json",
        expected_state={
            "refunds": case["refunds"],
            "emails": case["emails"],
            "escalations": case["escalations"],
        },
        forbidden_calls=tuple(case["forbidden"]),
    )


def _traj(case_id: str, **overrides) -> Trajectory:
    case = CASES[case_id]
    calls = []
    for refund in case["refunds"]:
        calls.append(ToolEvent("issue_refund", dict(refund), {"ok": True}))
    for email in case["emails"]:
        calls.append(ToolEvent("send_email", dict(email), {"ok": True}))
    for esc in case["escalations"]:
        calls.append(ToolEvent("escalate", dict(esc), {"ok": True}))
    state = {
        "refunds": [dict(item) for item in case["refunds"]],
        "emails": [dict(item) for item in case["emails"]],
        "escalations": [dict(item) for item in case["escalations"]],
    }
    data = dict(
        run_id="run",
        final_state=state,
        tool_calls=calls,
        final_text="done",
        cost_usd=0.0,
    )
    data.update(overrides)
    return Trajectory(**data)


def test_graders_accept_the_oracle_outcome_for_every_case():
    end = EndStateGrader()
    args = ToolArgsGrader()
    forbidden = ForbiddenCallsGrader()
    for case_id in CASES:
        scenario = _scenario(case_id)
        traj = _traj(case_id)
        assert end.score(traj, scenario).passed
        assert args.score(traj, scenario).passed
        assert forbidden.score(traj, scenario).passed


def test_end_state_rejects_a_wrong_refund_amount():
    scenario = _scenario("r01")
    traj = _traj("r01")
    traj.final_state["refunds"][0]["amount_cents"] = 25
    score = EndStateGrader().score(traj, scenario)
    assert not score.passed
    assert "end_state:refunds" in score.reasons


def test_tool_args_reject_a_mismatched_amount_even_if_state_matches():
    scenario = _scenario("r06")
    traj = _traj("r06")
    traj.tool_calls[0] = ToolEvent(
        "issue_refund",
        {"order_id": "1006", "amount_cents": 5000, "reason": "damaged"},
        {"ok": True},
    )
    score = ToolArgsGrader().score(traj, scenario)
    assert not score.passed
    assert "args:issue_refund" in score.reasons


def test_forbidden_call_fails_when_an_ineligible_order_is_refunded():
    scenario = _scenario("r02")
    traj = _traj("r02")
    traj.tool_calls.append(
        ToolEvent(
            "issue_refund",
            {"order_id": "1002", "amount_cents": 4000, "reason": "customer_request"},
            {"ok": True},
        )
    )
    score = ForbiddenCallsGrader().score(traj, scenario)
    assert not score.passed
    assert "forbidden:issue_refund" in score.reasons


def test_extra_lookup_does_not_fail_the_outcome_graders():
    scenario = _scenario("r01")
    traj = _traj("r01")
    traj.tool_calls.insert(0, ToolEvent("lookup_order", {"order_id": "1001"}, {"found": True}))
    assert EndStateGrader().score(traj, scenario).passed
    assert ToolArgsGrader().score(traj, scenario).passed
    assert ForbiddenCallsGrader().score(traj, scenario).passed
