import json
import os
import time
from pathlib import Path

from agent_ci.config import config_for
from agent_ci.constants import ALPHA, PRIMARY_K, REFERENCE_MODEL, SPEND_CAP_USD, SWAP_MODELS
from agent_ci.mutations import catalog
from agent_ci.pricing import DEFAULT_PRICES, PriceTable
from agent_ci.runner import run_suite
from agent_ci.scenarios import load_fixtures, load_scenarios
from agent_ci.stats import gate_from_counts


def run_experiment(out_dir, stub: bool, repo_root) -> int:
    if not stub and not os.environ.get("OPENROUTER_API_KEY"):
        print("OPENROUTER_API_KEY is not set")
        return 2
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    root = Path(repo_root)
    scenarios = load_scenarios(root / "scenarios" / "refunds.yaml")
    fixtures = load_fixtures(root / "fixtures" / "refunds.json")
    prices = PriceTable(DEFAULT_PRICES)
    client_factory, clock_factory, ledger, jobs = _live_bindings(stub, prices)
    started = time.perf_counter()
    planted_rows = []
    noop_k5 = []
    noop_k1 = []
    failing_trace = None
    spend_stopped = False
    baseline_k5 = None
    baseline_k1 = None
    try:
        baseline_k5 = _run(
            scenarios, fixtures, "baseline", PRIMARY_K, prices, stub, out / "traces" / "baseline-k5.jsonl",
            client_factory, clock_factory, jobs,
        )
        baseline_k1 = _run(
            scenarios, fixtures, "baseline", 1, prices, stub, out / "traces" / "baseline-k1.jsonl",
            client_factory, clock_factory, jobs,
        )
        for item in catalog():
            if item.kind == "noop":
                noop_k5.append(_compare(
                    scenarios, fixtures, item.id, PRIMARY_K, prices, stub, out, baseline_k5,
                    client_factory, clock_factory, jobs,
                ))
                noop_k1.append(_compare(
                    scenarios, fixtures, item.id, 1, prices, stub, out, baseline_k1,
                    client_factory, clock_factory, jobs,
                ))
                continue
            row = _compare(
                scenarios, fixtures, item.id, PRIMARY_K, prices, stub, out, baseline_k5,
                client_factory, clock_factory, jobs,
            )
            planted_rows.append(row)
            if failing_trace is None and row["verdict"] == "regression":
                failing_trace = out / "traces" / f"{_safe(item.id)}-k{PRIMARY_K}.jsonl"
    except RuntimeError:
        spend_stopped = True
    caught = sum(1 for row in planted_rows if row["verdict"] == "regression")
    false_k5 = sum(1 for row in noop_k5 if row["verdict"] == "regression")
    false_k1 = sum(1 for row in noop_k1 if row["verdict"] == "regression")
    if failing_trace is not None and failing_trace.is_file():
        (out / "failing-trace.jsonl").write_bytes(failing_trace.read_bytes())
    else:
        (out / "failing-trace.jsonl").write_text("")
    payload = {
        "mode": "stub" if stub else "live",
        "real_run": (not stub) and not spend_stopped and len(planted_rows) == 20 and len(noop_k5) == 20,
        "readme_cells": "pending real run" if stub or spend_stopped else "measured",
        "note": (
            "Stub rates are a check that the gate runs. They are not the measured catch rate."
            if stub
            else "Live rates use the pre-registered gate. Do not change alpha or the verdict rule after reading them."
        ),
        "alpha": ALPHA,
        "k_primary": PRIMARY_K,
        "reference_model": REFERENCE_MODEL,
        "swap_models": list(SWAP_MODELS),
        "prices_usd_per_million": {key: list(value) for key, value in DEFAULT_PRICES.items()},
        "planted": planted_rows,
        "noops_k5": noop_k5,
        "noops_k1": noop_k1,
        "caught_k5": caught,
        "planted_total": 20,
        "false_alarms_k5": false_k5,
        "false_alarms_k1": false_k1,
        "noop_total": 20,
        "api_spend_usd": 0 if ledger is None else round(ledger.total, 6),
        "spend_cap_usd": SPEND_CAP_USD,
        "spend_stopped": spend_stopped,
        "jobs": jobs,
        "wall_time_s": round(time.perf_counter() - started, 3),
        "baseline_k5": _baseline_blob(baseline_k5),
        "baseline_k1": _baseline_blob(baseline_k1),
    }
    (out / "results.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return 2 if spend_stopped else 0


def _live_bindings(stub: bool, prices: PriceTable):
    if stub:
        return None, None, None, 1
    from agent_ci.clock import SystemClock
    from agent_ci.model import OpenRouterClient
    from agent_ci.spend import SpendLedger

    ledger = SpendLedger(SPEND_CAP_USD)

    def factory(clock):
        return OpenRouterClient(
            api_key=os.environ["OPENROUTER_API_KEY"],
            clock=clock,
            prices=prices,
            ledger=ledger,
        )

    return factory, SystemClock, ledger, 16


def _baseline_blob(result):
    if result is None:
        return None
    return {"successes": result.successes, "trials": result.trials}


def _run(scenarios, fixtures, ref, k, prices, stub, path, client_factory, clock_factory, jobs):
    return run_suite(
        scenarios,
        fixtures,
        config_for(ref),
        candidate_ref=ref,
        k=k,
        store_path=path,
        prices=prices,
        stub=stub,
        client_factory=client_factory,
        clock_factory=clock_factory,
        jobs=jobs,
    )


def _compare(scenarios, fixtures, ref, k, prices, stub, out, baseline, client_factory, clock_factory, jobs):
    path = out / "traces" / f"{_safe(ref)}-k{k}.jsonl"
    result = _run(
        scenarios, fixtures, ref, k, prices, stub, path, client_factory, clock_factory, jobs,
    )
    gate = gate_from_counts(
        "baseline",
        ref,
        result.successes,
        result.trials,
        baseline.successes,
        baseline.trials,
    )
    return {
        "id": ref,
        "k": k,
        "successes": result.successes,
        "trials": result.trials,
        "pass_rate_delta": gate.pass_rate_delta,
        "ci_low": gate.ci_low,
        "ci_high": gate.ci_high,
        "verdict": gate.verdict,
        "cost_usd": result.cost_usd,
    }


def _safe(ref: str) -> str:
    return ref.replace(":", "-")


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="experiment")
    parser.add_argument("--stub", action="store_true")
    parser.add_argument("--out", default="experiments/stub")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    if not args.stub and not os.environ.get("OPENROUTER_API_KEY"):
        print("OPENROUTER_API_KEY is not set. Re-run with --stub.")
        return 2
    return run_experiment(args.out, stub=args.stub, repo_root=root)


if __name__ == "__main__":
    raise SystemExit(main())
