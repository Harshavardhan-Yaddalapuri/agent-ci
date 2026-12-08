from collections import defaultdict

from agent_ci.stats import gate_from_counts, wilson_interval
from agent_ci.trace import read_records
from agent_ci.types import GateResult


def summarize(path, baseline_ref: str, candidate_ref: str) -> tuple[GateResult, dict]:
    records = read_records(path)
    runs = [item for item in records if item["record"] == "run"]
    scores = defaultdict(list)
    for item in records:
        if item["record"] == "score":
            scores[item["run_id"]].append(item)
    counts = {}
    rows = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for ref in (baseline_ref, candidate_ref):
        hits = 0
        total = 0
        for run in runs:
            if run["candidate_ref"] != ref:
                continue
            total += 1
            passed = bool(scores[run["id"]]) and all(score["passed"] for score in scores[run["id"]])
            bucket = rows[run["scenario_id"]][ref]
            bucket[1] += 1
            if passed:
                hits += 1
                bucket[0] += 1
        counts[ref] = (hits, total)
    if counts[baseline_ref][1] == 0 or counts[candidate_ref][1] == 0:
        raise KeyError("missing candidate in trace")
    base_hits, base_n = counts[baseline_ref]
    cand_hits, cand_n = counts[candidate_ref]
    gate = gate_from_counts(baseline_ref, candidate_ref, cand_hits, cand_n, base_hits, base_n)
    return gate, {"counts": counts, "rows": rows}


def render(gate: GateResult, detail: dict) -> str:
    counts = detail["counts"]
    lines = [
        "# Gate report",
        "",
        f"Baseline `{gate.baseline_ref}` passed {counts[gate.baseline_ref][0]} of {counts[gate.baseline_ref][1]} trials.",
        _wilson_line("Baseline", *counts[gate.baseline_ref]),
        f"Candidate `{gate.candidate_ref}` passed {counts[gate.candidate_ref][0]} of {counts[gate.candidate_ref][1]} trials.",
        _wilson_line("Candidate", *counts[gate.candidate_ref]),
        f"Pass-rate delta {gate.pass_rate_delta:.6f}.",
        f"95% Newcombe interval [{gate.ci_low:.6f}, {gate.ci_high:.6f}].",
        f"Verdict: {gate.verdict}.",
        "",
        "## Scenarios",
        "",
        "| scenario | baseline | candidate |",
        "| --- | --- | --- |",
    ]
    for scenario_id in sorted(detail["rows"]):
        base = detail["rows"][scenario_id][gate.baseline_ref]
        cand = detail["rows"][scenario_id][gate.candidate_ref]
        lines.append(f"| {scenario_id} | {_cell(base)} | {_cell(cand)} |")
    lines.append("")
    return "\n".join(lines)


def _cell(pair) -> str:
    hits, total = pair
    low, high = wilson_interval(hits, total)
    return f"{hits}/{total} [{low:.4f}, {high:.4f}]"


def _wilson_line(label: str, hits: int, total: int) -> str:
    low, high = wilson_interval(hits, total)
    rate = 0.0 if total == 0 else hits / total
    return f"{label} pass rate {rate:.4f}. Wilson 95% interval [{low:.4f}, {high:.4f}]."
