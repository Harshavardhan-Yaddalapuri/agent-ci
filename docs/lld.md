# Low-level design

Reference for the modules that ship in v1. The behavior below is what the code does.

## Modules

`agent_ci.types` holds the records. `Scenario`, `Run`, `Span`, `Score`, `Mutation`, `GateResult`, `AgentConfig`, `Trajectory`, `ToolEvent`, `ToolCall`, and `ModelResponse` are dataclasses. `Mutation.apply(agent_config, seed)` returns a new `AgentConfig`. It does not edit the input.

`agent_ci.config.baseline_config()` builds the reference prompt, the eight tool schemas, `max_retries=1`, and `context_limit=100000`. `config_for(ref)` returns that config, or the same config after one catalog mutation. An unknown ref raises `KeyError`.

`agent_ci.tools.ToolRegistry.from_fixtures(fixtures, clock)` deep-copies the fixture dict and resets `refunds`, `emails`, `notes`, and `escalations`. `call(name, args)` advances the clock by 1 ms and runs one pure function. Unknown names return `{"ok": false, "error": "unknown_tool"}` and do not change state. `check_refund_eligibility` is the policy. The other tools read or append.

`agent_ci.model.ScriptedModel.complete(messages, tools, model, seed)` and `OpenRouterClient.complete(messages, tools, model, seed)` both return `ModelResponse`. The response carries `content`, `tool_calls`, `tokens_in`, `tokens_out`, and `error`.

`agent_ci.agent.Agent.run(task, tools)` runs the tool loop and returns a `Trajectory`. The constructor takes the model client, config, clock, price table, trace store, run id, and seed.

`agent_ci.graders` exposes `EndStateGrader`, `ToolArgsGrader`, and `ForbiddenCallsGrader`. Each has `score(traj, scenario) -> Score`. `grade_all` returns the three scores in that order. A trial passes when every score has `passed` true.

`agent_ci.runner.run_suite` repeats every scenario `k` times. `agent_ci.stats.gate_from_counts` turns two success counts into a `GateResult`. `agent_ci.cli.execute` is the process entry. `agent_ci.report.summarize` rebuilds a gate from a trace file.

`agent_ci.trace.TraceStore.write(span)` validates the span and buffers a JSON line. `close` writes a temp file and renames it onto the destination. `agent_ci.clock.ManualClock` is the stub clock. `SystemClock` is the live clock. `agent_ci.pricing.PriceTable.cost(model, tokens_in, tokens_out)` uses dollars per one million tokens. `agent_ci.spend.SpendLedger` stops a new live call when `total` is already at the cap.

## Single run

```mermaid
sequenceDiagram
  participant R as runner
  participant A as Agent
  participant M as ModelClient
  participant T as ToolRegistry
  participant S as TraceStore
  R->>A: run(task, registry)
  A->>M: complete(messages, schemas, model, seed)
  M-->>A: ModelResponse
  A->>S: write(model span)
  alt response.error and retries remain
    A->>M: complete(same messages)
  else tool calls
    A->>T: call(name, args)
    T-->>A: result
    A->>S: write(tool span)
  else final text
    A-->>R: Trajectory
  end
  R->>S: write_score and write_run
```

The loop stops at 8 model calls. A model error is retried only when `attempt < max_retries`. The same messages are sent again. A tool result with `error` of `timeout` or `http_429` is retried the same way when the tool name is in `retry_tools`. The failed attempt is a span. It is not a graded tool call. Any other tool result is appended once. The registry is new for every trial, so a second trial sees the fixture faults again.

## K-trial gate

```mermaid
sequenceDiagram
  participant C as CLI
  participant R as runner
  participant G as stats
  C->>R: run_suite(baseline, k)
  C->>R: run_suite(candidate, k)
  C->>G: gate_from_counts
  G-->>C: GateResult
  C->>C: write markdown and exit
```

Both suites append to one `TraceStore`. The CLI closes it once. The verdict reads the file back, so `agent-ci report` sees the same counts the process just wrote.

Pass rate is `successes / trials` over every scenario-trial. The difference is the candidate rate minus the baseline rate. `ci_low` and `ci_high` are the Newcombe interval around that difference, built from the two Wilson intervals, with z = 1.959963984540054. The verdict is `regression` when `ci_high < 0`. Otherwise it is `pass`. Alpha is not a CLI flag.

## Experiment

```mermaid
sequenceDiagram
  participant E as scripts/experiment.py
  participant R as runner
  participant F as results.json
  E->>R: baseline k=5 and k=1
  loop each planted id
    E->>R: candidate k=5
  end
  loop each noop id
    E->>R: candidate k=5 and k=1
  end
  E->>F: counts, intervals, spend, wall time
```

`--stub` uses `ScriptedModel` and one thread. Without `--stub`, the script uses `OpenRouterClient`, `SystemClock`, and 16 threads. A missing key exits 2 before any suite. A spend-cap error stops the loop, writes the rows finished so far, and exits 2. `real_run` is true only for a finished live run.

## CLI

`agent-ci run` arguments:

- `--baseline` and `--candidate`. A ref is `baseline`, `prompt_edit:N`, `tool_schema:N`, `model_swap:N`, `removed_retry:N`, `truncated_context:N` with N in 0..3, or `noop:N` with N in 0..19.
- `--k`, default 5.
- `--stub`. Without it, a missing `OPENROUTER_API_KEY` exits 2.
- `--scenarios`, default `scenarios/refunds.yaml`.
- `--fixtures`, default `fixtures/refunds.json`.
- `--traces` and `--report`, both required.

`agent-ci report` arguments are `--traces`, `--baseline`, `--candidate`, and `--out`.

Exit codes:

- 0, verdict `pass`.
- 1, verdict `regression`.
- 2, bad arguments, unknown ref, missing key, missing rows in the trace, or the spend cap.

The run report is markdown. It states both pass counts, both Wilson intervals, the delta, the Newcombe interval, the verdict, a scenario table, the summed cost, the wall time, and the reference model id. The report command repeats the statistical part and does not invent a wall time.

## Run record

There is no persisted state machine. A trial function either writes `status` `scored` or raises. The agent does not write a `running` row. Re-running a command truncates by replacing the file. It does not resume a half-written trial. Stub inputs and a reset `ManualClock` make the replacement byte-identical.

The scripted model returns `error="transient"` the first time it sees an opening message list on that instance. The baseline config allows one retry, so the second call continues. Separately, `fixtures/refunds.json` lists `transient_faults`. The registry returns that error on the first call to the named tool and then behaves normally. `removed_retry` seed 0 drops `lookup_order`, seed 1 drops `check_refund_eligibility`, seed 2 drops `issue_refund`, and seed 3 drops `send_email`. `max_retries` stays 1. If the model is shown a `timeout` or `http_429` tool result, the scripted model stops. Baseline retries those four tools, so it still passes every scenario.

## How it is tested

`tests/test_stats.py` locks the Wilson values and the pre-registered gate counts. `tests/test_pricing.py` locks the price table. `tests/test_trace.py` locks the span check. `tests/test_graders.py` scores fixed trajectories. `tests/test_tools.py` checks the oracle against the tools and the YAML. `tests/test_mutations.py` checks determinism. `tests/test_agent.py` checks a full baseline pass, byte-identical traces, and the defect examples. `tests/test_cli.py` checks exit codes and `report`. `tests/test_openrouter.py` uses a fake transport. The live test is marked `live` and skips without `OPENROUTER_API_KEY`. `tests/test_experiment.py` runs `--stub` into a temp directory. `.github/workflows/ci.yml` runs pytest, then expects exit 1 for `prompt_edit:3` at k=1 and exit 0 for `noop:0` at k=1.
