import argparse
import os
import sys
import time
from pathlib import Path

from agent_ci.config import config_for
from agent_ci.constants import REFERENCE_MODEL, SPEND_CAP_USD
from agent_ci.pricing import DEFAULT_PRICES, PriceTable
from agent_ci.report import render, summarize
from agent_ci.runner import run_suite
from agent_ci.scenarios import load_fixtures, load_scenarios
from agent_ci.trace import TraceStore


def execute(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-ci")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run")
    run.add_argument("--baseline", required=True)
    run.add_argument("--candidate", required=True)
    run.add_argument("--k", type=int, default=5)
    run.add_argument("--stub", action="store_true")
    run.add_argument("--scenarios", default="scenarios/refunds.yaml")
    run.add_argument("--fixtures", default="fixtures/refunds.json")
    run.add_argument("--traces", required=True)
    run.add_argument("--report", required=True)

    report = sub.add_parser("report")
    report.add_argument("--traces", required=True)
    report.add_argument("--baseline", required=True)
    report.add_argument("--candidate", required=True)
    report.add_argument("--out", required=True)

    args = parser.parse_args(argv)
    if args.command == "report":
        return _report(args)
    return _run(args)


def _run(args) -> int:
    if args.k < 1:
        print("k must be at least 1", file=sys.stderr)
        return 2
    if not args.stub and not os.environ.get("OPENROUTER_API_KEY"):
        print("OPENROUTER_API_KEY is not set. Re-run with --stub or set the key.", file=sys.stderr)
        return 2
    try:
        baseline_cfg = config_for(args.baseline)
        candidate_cfg = config_for(args.candidate)
    except KeyError as exc:
        print(f"unknown ref {exc}", file=sys.stderr)
        return 2
    scenarios = load_scenarios(args.scenarios)
    fixtures = load_fixtures(args.fixtures)
    prices = PriceTable(DEFAULT_PRICES)
    store = TraceStore(args.traces)
    started = time.perf_counter()
    try:
        if args.stub:
            baseline = run_suite(
                scenarios,
                fixtures,
                baseline_cfg,
                candidate_ref=args.baseline,
                k=args.k,
                store_path=args.traces,
                prices=prices,
                stub=True,
                store=store,
            )
            candidate = run_suite(
                scenarios,
                fixtures,
                candidate_cfg,
                candidate_ref=args.candidate,
                k=args.k,
                store_path=args.traces,
                prices=prices,
                stub=True,
                store=store,
            )
        else:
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

            baseline = run_suite(
                scenarios,
                fixtures,
                baseline_cfg,
                candidate_ref=args.baseline,
                k=args.k,
                store_path=args.traces,
                prices=prices,
                stub=False,
                store=store,
                client_factory=factory,
                clock_factory=SystemClock,
            )
            candidate = run_suite(
                scenarios,
                fixtures,
                candidate_cfg,
                candidate_ref=args.candidate,
                k=args.k,
                store_path=args.traces,
                prices=prices,
                stub=False,
                store=store,
                client_factory=factory,
                clock_factory=SystemClock,
            )
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        store.close()
    wall = time.perf_counter() - started
    gate, detail = summarize(args.traces, args.baseline, args.candidate)
    text = render(gate, detail)
    text += f"\nCost USD {baseline.cost_usd + candidate.cost_usd:.6f}.\n"
    text += f"Wall time seconds {wall:.3f}.\n"
    text += f"Reference model `{REFERENCE_MODEL}`.\n"
    Path(args.report).write_text(text)
    print(text)
    return 1 if gate.verdict == "regression" else 0


def _report(args) -> int:
    try:
        gate, detail = summarize(args.traces, args.baseline, args.candidate)
    except KeyError:
        print("trace is missing baseline or candidate runs", file=sys.stderr)
        return 2
    text = render(gate, detail)
    Path(args.out).write_text(text)
    print(text)
    return 1 if gate.verdict == "regression" else 0


def main(argv: list[str] | None = None) -> None:
    raise SystemExit(execute(argv))


if __name__ == "__main__":
    main()
