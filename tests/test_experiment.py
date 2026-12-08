import json

from agent_ci.experiment import run_experiment

from tests.conftest import ROOT


def test_stub_experiment_is_labeled_and_needs_no_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    out = tmp_path / "stub"
    code = run_experiment(out_dir=out, stub=True, repo_root=ROOT)
    assert code == 0
    payload = json.loads((out / "results.json").read_text())
    assert payload["mode"] == "stub"
    assert payload["real_run"] is False
    assert payload["api_spend_usd"] == 0
    assert payload["alpha"] == 0.05
    assert payload["k_primary"] == 5
    assert "pending real run" in payload["readme_cells"]
    assert (out / "failing-trace.jsonl").is_file()
    trace = (out / "failing-trace.jsonl").read_text().splitlines()
    assert trace
    assert json.loads(trace[0])["record"] in {"span", "run", "score"}
