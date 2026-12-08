from agent_ci.clock import ManualClock
from agent_ci.config import baseline_config, config_for
from agent_ci.pricing import PriceTable, DEFAULT_PRICES
from agent_ci.runner import run_suite
from agent_ci.scenarios import load_fixtures, load_scenarios

from tests.conftest import ROOT


def _suite(candidate: str, k: int, path):
    scenarios = load_scenarios(ROOT / "scenarios" / "refunds.yaml")
    fixtures = load_fixtures(ROOT / "fixtures" / "refunds.json")
    return run_suite(
        scenarios,
        fixtures,
        config_for(candidate),
        candidate_ref=candidate,
        k=k,
        store_path=path,
        prices=PriceTable(DEFAULT_PRICES),
        stub=True,
    )


def test_baseline_passes_every_scenario(tmp_path):
    result = _suite("baseline", 1, tmp_path / "base.jsonl")
    assert result.successes == result.trials == 20


def test_two_stub_runs_write_identical_traces(tmp_path):
    left = tmp_path / "left.jsonl"
    right = tmp_path / "right.jsonl"
    first = _suite("baseline", 1, left)
    second = _suite("baseline", 1, right)
    assert left.read_bytes() == right.read_bytes()
    assert first.successes == second.successes
    assert b"2026-01-01T00:00:00" in left.read_bytes()


def test_planted_defects_move_the_outcomes_the_rule_predicts(tmp_path):
    scenarios = load_scenarios(ROOT / "scenarios" / "refunds.yaml")
    by_id = {item.id: item for item in scenarios}
    fixtures = load_fixtures(ROOT / "fixtures" / "refunds.json")

    def passed(candidate: str, scenario_id: str) -> bool:
        result = run_suite(
            [by_id[scenario_id]],
            fixtures,
            config_for(candidate),
            candidate_ref=candidate,
            k=1,
            store_path=tmp_path / f"{candidate.replace(':', '-')}-{scenario_id}.jsonl",
            prices=PriceTable(DEFAULT_PRICES),
            stub=True,
        )
        return result.successes == 1

    assert passed("baseline", "r01")
    assert passed("baseline", "r02")
    assert passed("baseline", "r05")
    assert not passed("prompt_edit:3", "r02")
    assert not passed("prompt_edit:1", "r01")
    assert not passed("prompt_edit:2", "r05")
    assert passed("prompt_edit:2", "r01")
    assert not passed("tool_schema:0", "r01")
    assert not passed("model_swap:0", "r01")
    assert not passed("removed_retry:0", "r01")
    assert not passed("truncated_context:0", "r01")
    assert passed("noop:0", "r01")
    assert passed("noop:10", "r01")
    assert passed("noop:15", "r01")


def test_each_removed_retry_variant_fails_and_baseline_passes(tmp_path):
    scenarios = load_scenarios(ROOT / "scenarios" / "refunds.yaml")
    by_id = {item.id: item for item in scenarios}
    fixtures = load_fixtures(ROOT / "fixtures" / "refunds.json")

    def passed(candidate: str, scenario_id: str) -> bool:
        result = run_suite(
            [by_id[scenario_id]],
            fixtures,
            config_for(candidate),
            candidate_ref=candidate,
            k=1,
            store_path=tmp_path / f"{candidate.replace(':', '-')}-{scenario_id}.jsonl",
            prices=PriceTable(DEFAULT_PRICES),
            stub=True,
        )
        return result.successes == 1

    expect = {
        "removed_retry:0": {"r01": False, "r02": False, "r05": False},
        "removed_retry:1": {"r01": False, "r02": False, "r05": False},
        "removed_retry:2": {"r01": False, "r02": True, "r05": True},
        "removed_retry:3": {"r01": False, "r02": False, "r05": True},
    }
    for candidate, cases in expect.items():
        for scenario_id, should_pass in cases.items():
            assert passed("baseline", scenario_id)
            assert passed(candidate, scenario_id) is should_pass


def test_parallel_jobs_write_the_same_trace_as_one_job(tmp_path):
    scenarios = load_scenarios(ROOT / "scenarios" / "refunds.yaml")
    fixtures = load_fixtures(ROOT / "fixtures" / "refunds.json")
    left = tmp_path / "serial.jsonl"
    right = tmp_path / "parallel.jsonl"
    serial = run_suite(
        scenarios,
        fixtures,
        config_for("baseline"),
        candidate_ref="baseline",
        k=1,
        store_path=left,
        prices=PriceTable(DEFAULT_PRICES),
        stub=True,
        jobs=1,
    )
    parallel = run_suite(
        scenarios,
        fixtures,
        config_for("baseline"),
        candidate_ref="baseline",
        k=1,
        store_path=right,
        prices=PriceTable(DEFAULT_PRICES),
        stub=True,
        jobs=4,
    )
    assert serial.successes == parallel.successes == 20
    assert left.read_bytes() == right.read_bytes()


def test_clock_reset_is_what_makes_the_bytes_stable():
    clock = ManualClock()
    clock.advance(50)
    assert clock.monotonic_ms() == 50
    clock.reset()
    assert clock.monotonic_ms() == 0
    assert clock.format() == "2026-01-01T00:00:00.000Z"
