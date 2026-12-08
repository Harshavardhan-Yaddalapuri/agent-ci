# Schema

v1 has no database. Scenarios are one YAML file. Traces are one JSONL file. A line is one JSON object with a `record` field. Nothing is indexed on disk. The fields below are the join keys the report and the gate use.

```mermaid
erDiagram
  SCENARIO ||--o{ RUN : "scenario_id"
  RUN ||--o{ SPAN : "run_id"
  RUN ||--o{ SCORE : "run_id"
  MUTATION ||--o{ RUN : "candidate_ref"
```

`MUTATION` is not a row in the trace. The candidate ref is the mutation id, or the string `baseline`.

## Scenario YAML

File `scenarios/refunds.yaml`. A list of 20 objects.

| field | type | meaning |
| --- | --- | --- |
| id | string | Scenario id, `r01` through `r20`. Join key for `Run.scenario_id`. |
| domain | string | Always `refunds` in v1. |
| task_text | string | User message. The order id is on the first line, as `Order 1001.` |
| fixtures_ref | string | Path of the shared fixture file, `fixtures/refunds.json`. |
| expected_state | object | `refunds`, `emails`, and `escalations` lists. Extra keys in the live tool state are ignored. |
| forbidden_calls | list of strings | Tool names that fail the trial if any call uses them. |

`expected_state.refunds` objects have `order_id`, `amount_cents`, and `reason`. `emails` objects have `customer_id` and `template`. `escalations` objects have `order_id` and `queue`. An empty list means zero matching calls and zero matching records.

The fixture file holds `orders`, `customers`, `policies`, and `transient_faults`. Each fault is a `tool` name and an `error` of `timeout` or `http_429`. The registry applies each fault once per trial, then removes it from the state dict before tools run. The registry adds empty `refunds`, `emails`, `notes`, and `escalations` for each trial. Notes are not graded.

## JSONL records

Each line is UTF-8 JSON, keys sorted, no extra spaces. `cost_usd` is rounded to 10 decimal places. The file ends when `TraceStore.close` renames the temp file into place.

### run

| field | type | meaning |
| --- | --- | --- |
| record | string | `run` |
| id | string | 16 hex chars. Join key for spans and scores. `sha256(scenario_id \| candidate_ref \| trial_idx \| seed)` truncated. |
| scenario_id | string | Matches `Scenario.id`. |
| candidate_ref | string | `baseline` or a mutation id. The gate groups on this. |
| trial_idx | int | Zero-based index inside the scenario. |
| seed | int | `1000 + trial_idx`. Passed to `complete`. The scripted model does not branch on it. |
| started_at | string | Clock time at the start of the trial, `YYYY-MM-DDTHH:MM:SS.mmmZ`. |
| cost_usd | number | Sum of that trial's span costs. |
| status | string | `scored` when the trial finishes. |

### span

| field | type | meaning |
| --- | --- | --- |
| record | string | `span` |
| id | string | 16 hex chars from the run id and the span index. |
| run_id | string | Join key to `run.id`. |
| kind | string | `model` or `tool`. Any other value fails validation. |
| name | string | Model id, or tool name. |
| args_hash | string | 16 hex chars. Model spans hash the messages, model id, seed, and tool names. Tool spans hash the arguments. |
| tokens_in | int | Prompt tokens. Zero for tool spans. Negative fails validation. |
| tokens_out | int | Completion tokens. Zero for tool spans. |
| latency_ms | int | Clock delta around the call. Negative fails validation. |
| cost_usd | number | Price-table cost for model spans. Zero for tool spans. |
| ts | string | Clock time when the span is written. The same pattern as `started_at`. |

The trace does not store prompt text, tool arguments, or the API key. Arguments are represented by `args_hash`.

### score

| field | type | meaning |
| --- | --- | --- |
| record | string | `score` |
| run_id | string | Join key to `run.id`. |
| grader | string | `end_state`, `tool_args`, or `forbidden_calls`. |
| passed | bool | True when that grader found no reasons. |
| reasons | list of strings | Stable codes such as `end_state:refunds`, `args:issue_refund`, `forbidden:issue_refund`. |

A trial passes when all three scores for its `run_id` have `passed` true. The report joins scores to runs on `run_id`, then groups runs by `candidate_ref`.

## Gate result

`GateResult` is not a JSONL record. It is the return value of the gate and the body of the markdown report.

| field | type | meaning |
| --- | --- | --- |
| baseline_ref | string | Ref that was run as the baseline. |
| candidate_ref | string | Ref that was run as the candidate. |
| pass_rate_delta | number | Candidate pass rate minus baseline pass rate. |
| ci_low | number | Lower Newcombe bound on that difference. |
| ci_high | number | Upper Newcombe bound. The verdict uses this. |
| verdict | string | `regression` if `ci_high < 0`, otherwise `pass`. |

## Indexes

There is no index file. These fields are the join keys, and the reason each one exists:

- `run.id` is the only key that ties a score and a span to one trial. Span order is not a key.
- `run.scenario_id` is how the report prints one row per scenario. It matches the YAML `id`.
- `run.candidate_ref` is how one trace file can hold both sides of a gate. The report refuses to score a ref that has zero runs.
- `span.kind` and `span.name` are filters for a reader. The gate does not join on them.
- `score.grader` separates the three outcome checks. The pass bit is the conjunction, not a majority.

`args_hash` is not a join key. It makes two stub traces comparable without storing the raw arguments.
