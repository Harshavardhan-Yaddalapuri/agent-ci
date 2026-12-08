import pytest

from agent_ci.stats import gate_from_counts, newcombe_interval, wilson_interval


def test_wilson_one_success_in_two_trials():
    low, high = wilson_interval(1, 2)
    assert low == pytest.approx(0.09453120573423074)
    assert high == pytest.approx(0.9054687942657693)


def test_wilson_eighty_one_of_one_hundred():
    low, high = wilson_interval(81, 100)
    assert low == pytest.approx(0.7222115462093562)
    assert high == pytest.approx(0.8748524849023126)


def test_wilson_zero_of_ten_touches_zero():
    low, high = wilson_interval(0, 10)
    assert low == pytest.approx(0.0, abs=1e-12)
    assert high == pytest.approx(0.2775327998628892)


def test_newcombe_five_point_drop_on_one_hundred():
    diff, low, high = newcombe_interval(95, 100, 100, 100)
    assert diff == pytest.approx(-0.05)
    assert low == pytest.approx(-0.11175046923191922)
    assert high == pytest.approx(-0.0033279408461572013)


def test_newcombe_equal_perfect_rates_cover_zero():
    diff, low, high = newcombe_interval(20, 20, 20, 20)
    assert diff == pytest.approx(0.0)
    assert low < 0 < high


def test_gate_rule_was_fixed_before_the_run():
    one_miss_at_k1 = gate_from_counts("baseline", "candidate", 19, 20, 20, 20)
    assert one_miss_at_k1.verdict == "pass"
    assert one_miss_at_k1.ci_high > 0

    five_misses_at_k1 = gate_from_counts("baseline", "candidate", 15, 20, 20, 20)
    assert five_misses_at_k1.verdict == "regression"
    assert five_misses_at_k1.ci_high < 0

    one_scenario_at_k5 = gate_from_counts("baseline", "candidate", 95, 100, 100, 100)
    assert one_scenario_at_k5.verdict == "regression"
    assert one_scenario_at_k5.pass_rate_delta == pytest.approx(-0.05)
