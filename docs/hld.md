# High-level design

## Problem

A small prompt or model change can quietly shift a tool-using agent. Replay tools such as cassette, agentverify, agent-retrace, and agentreplay record runs. They do not publish a measured catch rate for planted regressions, or a measured false-alarm rate for changes that should not matter. agent-retrace's own README notes that tests against a real model are flaky.

agent-ci is a regression gate that reports those two rates from a fixed suite. It does not speak for, or claim endorsement by, any of those projects.

## Who it is for

The engineer who owns agent quality. The first thing a hiring manager should see is the results table in the README. That table is filled only by a real model run. Until `OPENROUTER_API_KEY` is set, the cells stay marked pending real run.

## Requirements

Functional.

- Load refund scenarios from YAML. Each scenario has an id, a domain, task text, a fixtures reference, an expected end state, and forbidden tool names.
- Run a reference agent. The agent is a plain tool loop over one model API. Tests and CI use a scripted model. A live run uses OpenRouter.
- Record JSONL spans for model calls and tool calls. A span carries tokens, latency, and cost.
- Grade the end state, the arguments of outcome-shaping tool calls, and forbidden calls. Do not require a specific tool-call path.
- Repeat each scenario for k trials. Report a pass rate and a Wilson interval.
- `agent-ci run --baseline A --candidate B` compares two configs, writes a markdown report, and returns an exit code.
- `agent-ci report` renders a report from a trace file.
- A seeded injector builds 20 planted regressions and 20 no-op changes.
- The experiment script runs the gate on those changes. `--stub` runs with no API key.

Non-functional, fixed before any experiment run.

- Primary gate uses k=5. The single-run gate uses k=1 so its false-alarm rate can be measured.
- Alpha is 0.05. The gate pools every scenario-trial into one proportion. The verdict uses the Newcombe interval on the difference `candidate pass rate - baseline pass rate`. The verdict is `regression` only when the upper bound is below zero. Otherwise the verdict is `pass`.
- Against a perfect baseline, that rule flags a k=1 drop of 5 or more scenarios out of 20. A drop of 4 does not. At k=5, a drop of 1 scenario does. This is the detection floor. It is not a target to tune toward.
- Catch target for the real run, at k=5, is at least 18 of 20 planted regressions. False-alarm target at k=5 is at most 1 of 20 no-op changes. The k=1 false-alarm count is reported as measured.
- A full real experiment should stay under $2 and under 10 minutes. This build stops live calls if spend reaches $5. No live calls have been made. Spend so far is $0.
- `pytest` from a fresh clone passes with no API key. Tests that call OpenRouter skip when `OPENROUTER_API_KEY` is unset.
- CPU and model API calls only. No GPU.

## Architecture

```mermaid
flowchart LR
  CLI["gate CLI"] --> RUN["k-trial runner"]
  SC["scenarios YAML + mock tool fixtures"] --> RUN
  RUN --> AG["Agent adapter"]
  AG --> MT["mock tool registry"]
  AG --> LLM["ModelClient"]
  RUN --> TR["trace writer JSONL"]
  TR --> GR["graders"]
  GR --> ST["pass rate and Wilson interval"]
  ST --> RPT["markdown report and exit code"]
  INJ["mutation apply"] --> AG
```

`ModelClient` has two adapters. `ScriptedModel` is deterministic. `OpenRouterClient` calls the live API. `ToolRegistry` is built from fixture files. Tools are pure functions over an in-memory state dict that is reset for every trial. `TraceStore` writes one JSONL file. `Clock` and `PriceTable` are injected so stub traces and costs do not depend on wall time or a live price feed.

## Decisions

These are the choices that were free. The brief already fixed JSONL, mock tools, outcome grading, seeded mutations, and the public signatures.

Gate statistic. Pooled Newcombe, alpha 0.05, as stated above. Rejected a per-scenario vote, and rejected failing the gate on any single failed trial. A single trial is the k=1 mode, which exists to measure false alarms, not to be the primary gate. The pooled interval treats repeated trials of one scenario as extra samples, so it is optimistic when a failure repeats. The report also prints each scenario's own Wilson interval so that optimism is visible. The verdict does not use those per-scenario intervals.

Reference model, chosen from the OpenRouter model list fetched on 2026-12-08, before any experiment run. The reference is `google/gemini-2.5-flash-lite` at $0.10 per 1M input tokens and $0.40 per 1M output tokens. It advertises tool calling and it is cheap enough that the planned call volume can fit under $2. The model-swap variants are `openai/gpt-4o-mini`, `meta-llama/llama-3.1-8b-instruct`, `amazon/nova-micro-v1`, and `mistralai/mistral-nemo`. Prices are in `agent_ci.pricing`. They are not refreshed during a run.

Domain. One support-refund desk. Eight tools. Twenty scenarios. The policy lives in `check_refund_eligibility`. Graders read refunds, emails, and escalations. Notes are not graded. An exact note string would fail a competent model that wrote different wording.

Data types. Dataclasses plus an explicit span check. Pydantic was rejected. Nothing else in the program needs it.

HTTP. `urllib` in the OpenRouter adapter. An SDK was rejected.

Context truncation keeps the system prompt and the tail of the rest. Task text puts the order id on the first line and a long digit-free note after it, so a small limit drops the order id. The four limits are 80, 120, 180, and 240 characters of non-system content.

Retry. The fixture file injects one transient fault per trial on four tools. `lookup_order` times out, `check_refund_eligibility` returns 429, `issue_refund` times out, and `send_email` returns 429. The second call to that tool in the same trial succeeds. The baseline config retries each of those tools once, so the model never sees the fault and the suite passes. Each `removed_retry` seed drops a different tool from that retry list and leaves `max_retries` at 1. The four configs are different. A dropped tool's fault reaches the model, the scripted model stops, and the scenarios that needed that tool fail. The graders and the gate rule are unchanged.

No-op changes keep the policy anchors, the tool names, the argument names, the model id, and the retry count. They add whitespace, swap the opening sentence, reorder the tool list, or re-pin the same model id.

Trace identity. Each stub trial gets a new `ScriptedModel` and a `ManualClock` reset to 2026-01-01T00:00:00Z. The runner writes the trace to a temp file and renames it into place when the command finishes. A second run with the same arguments overwrites the file with the same bytes. Stub trials run one at a time. A live experiment runs trials on 16 threads so the call volume can finish inside the time budget. Each trial still has its own clock, model client, and tool state. The spend ledger is locked. Calls already in flight can pass the $5 cap by a small amount. The next call stops.

Skill installs. Both `npx skills` installs succeeded. The libraries sit in `.agents/` and are gitignored. `OPENROUTER_API_KEY` was missing at the start of the build, so the real experiment is pending.

Tickets. The spec was sliced into tracer bullets under `.scratch/agent-ci-v1/issues/`. That directory is gitignored. The durable plan is this document. The quiz step in the ticketing skill was skipped because the brief says to pick the simplest reading and continue.

Implementation owner. This package is one coupled unit. It stays in one working tree. Parallel workers on the same checkout would overwrite each other's files.

## Scaling and failure modes

Flaky models. k trials and a confidence interval exist because a live model does not repeat itself. The k=1 gate will false-alarm more often. That rate is a result, not a failure of the run.

Rate limits. The live client treats HTTP 429, 500, 502, 503, and 504, and a 30 second timeout, as a model error. The agent retries that error up to `max_retries`. A 401 or 403 raises. The run stops.

Cost blowups. Every live response adds token cost to a ledger. At $5 the experiment stops and writes the partial result. The price table is fixed for the run. A model id missing from the table raises, so a swap cannot be silently free.

Optimistic interval. See the gate decision. Do not read a borderline stub verdict as evidence about a live model.

Hung CI. CI uses the scripted model only. It does not call OpenRouter.

## Trust boundaries

The API key is read from `OPENROUTER_API_KEY` inside the live client. It is not written to traces, reports, or logs. Traces store token counts, hashes, and costs, not prompt text.

Model output selects a tool name and JSON arguments. The registry accepts only the eight known tools. Unknown names and bad argument types return an error result and do not change refund state. Tools do not shell out and do not call the network. Fixture data is local JSON.

A candidate config can change the prompt, the schemas the model sees, the model id, the retry count, and the context limit. It cannot replace the Python tool implementations. Schema mutations break the model's view, not the money-moving checks inside the tool.
