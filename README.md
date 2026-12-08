# agent-ci

agent-ci is a regression gate for tool-using agents. It runs a fixed refund suite, grades the outcome, and reports whether a candidate config is worse than a baseline. The number it exists to publish is its own measured catch rate.

Replay tools can store a run. They do not publish how often the gate catches a planted regression, or how often a no-op change looks like one. A small prompt or model change can move an agent without a failing unit test. agent-retrace notes that tests against a real model are flaky. This repo measures that, on one support-refund desk. It is not affiliated with those projects.

## Results

The cells below are filled only by a live OpenRouter run. The key was not set for this build, so they are pending. Do not replace them with stub output.

| measurement | value |
| --- | --- |
| 20 planted regressions caught, k=5 | pending real run |
| 20 no-op changes, single-run gate false alarms | pending real run |
| 20 no-op changes, k=5 gate false alarms | pending real run |
| cost per run | pending real run |
| wall time per run | pending real run |

The live run, when the key is set, uses `google/gemini-2.5-flash-lite` as the reference. The model-swap variants are `openai/gpt-4o-mini`, `meta-llama/llama-3.1-8b-instruct`, `amazon/nova-micro-v1`, and `mistralai/mistral-nemo`. Prices are the OpenRouter list from 2026-12-08, in dollars per one million tokens, stored in `agent_ci.pricing`. The gate rule was fixed before any run. Alpha is 0.05. The verdict is a regression only when the upper Newcombe bound on the pass-rate difference is below zero.

A stub failing trace, committed so the file shape is visible, is [`experiments/stub/failing-trace.jsonl`](experiments/stub/failing-trace.jsonl). It is not a live measurement. [`experiments/stub/results.json`](experiments/stub/results.json) is the stub script output and is marked `real_run: false`.

Total API spend for this build is $0.

## 60-second quickstart

From a fresh clone, with no API key:

```bash
python -m pip install -e ".[dev]"
pytest
agent-ci run --baseline baseline --candidate noop:0 --k 1 --stub \
  --traces /tmp/noop.jsonl --report /tmp/noop.md
agent-ci report --traces /tmp/noop.jsonl --baseline baseline --candidate noop:0 \
  --out /tmp/noop-again.md
```

`pytest` passes. The no-op command exits 0. This command exits 1:

```bash
agent-ci run --baseline baseline --candidate prompt_edit:3 --k 1 --stub \
  --traces /tmp/bad.jsonl --report /tmp/bad.md
```

Repeat the stub experiment:

```bash
python scripts/experiment.py --stub --out experiments/stub
```

A live run is the same script without `--stub`, with `OPENROUTER_API_KEY` set. It stops if spend reaches $5.

## Docs

- [High-level design](docs/hld.md)
- [Low-level design](docs/lld.md)
- [Schema](docs/schema.md)

## What v1 is not

No hosted dashboard, no auth, no production monitor, no training, no record and replay, no LLM judge, and no second domain. Tools are in-process fixtures. Traces are JSONL.
