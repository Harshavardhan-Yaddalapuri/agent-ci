import json
import subprocess
import sys

from agent_ci.cli import execute
from agent_ci.config import config_for
from agent_ci.runner import run_suite
from agent_ci.scenarios import load_fixtures, load_scenarios
from agent_ci.pricing import DEFAULT_PRICES, PriceTable
from agent_ci.stats import gate_from_counts

from tests.conftest import ROOT


def test_suite_gate_matches_the_preregistered_blind_spot(tmp_path):
    scenarios = load_scenarios(ROOT / "scenarios" / "refunds.yaml")
    fixtures = load_fixtures(ROOT / "fixtures" / "refunds.json")

    def counts(candidate: str, k: int):
        result = run_suite(
            scenarios,
            fixtures,
            config_for(candidate),
            candidate_ref=candidate,
            k=k,
            store_path=tmp_path / f"{candidate.replace(':', '-')}-k{k}.jsonl",
            prices=PriceTable(DEFAULT_PRICES),
            stub=True,
        )
        return result.successes, result.trials

    base_k1 = counts("baseline", 1)
    no_esc_k1 = counts("prompt_edit:2", 1)
    no_esc_k5 = counts("prompt_edit:2", 5)
    noop_k1 = counts("noop:4", 1)
    dollars_k1 = counts("prompt_edit:1", 1)

    assert gate_from_counts("baseline", "prompt_edit:2", *no_esc_k1, *base_k1).verdict == "pass"
    base_k5 = (base_k1[0] * 5, base_k1[1] * 5)
    assert gate_from_counts("baseline", "prompt_edit:2", *no_esc_k5, *base_k5).verdict == "regression"
    assert gate_from_counts("baseline", "noop:4", *noop_k1, *base_k1).verdict == "pass"
    assert gate_from_counts("baseline", "prompt_edit:1", *dollars_k1, *base_k1).verdict == "regression"


def test_run_command_exit_codes(tmp_path):
    traces = tmp_path / "gate.jsonl"
    report = tmp_path / "gate.md"
    planted = execute(
        [
            "run",
            "--baseline",
            "baseline",
            "--candidate",
            "prompt_edit:3",
            "--k",
            "1",
            "--stub",
            "--scenarios",
            str(ROOT / "scenarios" / "refunds.yaml"),
            "--fixtures",
            str(ROOT / "fixtures" / "refunds.json"),
            "--traces",
            str(traces),
            "--report",
            str(report),
        ]
    )
    assert planted == 1
    text = report.read_text()
    assert "regression" in text
    assert "prompt_edit:3" in text

    noop = execute(
        [
            "run",
            "--baseline",
            "baseline",
            "--candidate",
            "noop:0",
            "--k",
            "1",
            "--stub",
            "--scenarios",
            str(ROOT / "scenarios" / "refunds.yaml"),
            "--fixtures",
            str(ROOT / "fixtures" / "refunds.json"),
            "--traces",
            str(tmp_path / "noop.jsonl"),
            "--report",
            str(tmp_path / "noop.md"),
        ]
    )
    assert noop == 0

    missing = execute(
        [
            "run",
            "--baseline",
            "baseline",
            "--candidate",
            "nope:1",
            "--k",
            "1",
            "--stub",
            "--scenarios",
            str(ROOT / "scenarios" / "refunds.yaml"),
            "--fixtures",
            str(ROOT / "fixtures" / "refunds.json"),
            "--traces",
            str(tmp_path / "bad.jsonl"),
            "--report",
            str(tmp_path / "bad.md"),
        ]
    )
    assert missing == 2


def test_report_command_recomputes_the_verdict(tmp_path):
    traces = tmp_path / "gate.jsonl"
    code = execute(
        [
            "run",
            "--baseline",
            "baseline",
            "--candidate",
            "model_swap:0",
            "--k",
            "1",
            "--stub",
            "--scenarios",
            str(ROOT / "scenarios" / "refunds.yaml"),
            "--fixtures",
            str(ROOT / "fixtures" / "refunds.json"),
            "--traces",
            str(traces),
            "--report",
            str(tmp_path / "first.md"),
        ]
    )
    assert code == 1
    again = tmp_path / "second.md"
    report_code = execute(
        [
            "report",
            "--traces",
            str(traces),
            "--baseline",
            "baseline",
            "--candidate",
            "model_swap:0",
            "--out",
            str(again),
        ]
    )
    assert report_code == 1
    text = again.read_text()
    assert "regression" in text
    scenario_row = next(line for line in text.splitlines() if line.startswith("| r01 |"))
    assert scenario_row.count("[") == 2


def test_console_script_agrees_with_execute():
    proc = subprocess.run(
        [sys.executable, "-m", "agent_ci.cli", "run", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert "--baseline" in proc.stdout


def test_live_command_without_a_key_exits_2(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    code = execute(
        [
            "run",
            "--baseline",
            "baseline",
            "--candidate",
            "noop:0",
            "--k",
            "1",
            "--scenarios",
            str(ROOT / "scenarios" / "refunds.yaml"),
            "--fixtures",
            str(ROOT / "fixtures" / "refunds.json"),
            "--traces",
            str(tmp_path / "live.jsonl"),
            "--report",
            str(tmp_path / "live.md"),
        ]
    )
    assert code == 2
