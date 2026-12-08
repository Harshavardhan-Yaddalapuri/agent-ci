import json

import pytest

from agent_ci.trace import TraceStore, validate_span
from agent_ci.types import Span


def _span(**overrides) -> Span:
    data = dict(
        id="span1",
        run_id="run1",
        kind="model",
        name="google/gemini-2.5-flash-lite",
        args_hash="abc123abc123abcd",
        tokens_in=10,
        tokens_out=4,
        latency_ms=5,
        cost_usd=0.000001,
        ts="2026-01-01T00:00:00.005Z",
    )
    data.update(overrides)
    return Span(**data)


def test_valid_span_passes():
    validate_span(_span())
    validate_span(_span(kind="tool", name="lookup_order", tokens_in=0, tokens_out=0, cost_usd=0))


@pytest.mark.parametrize(
    "overrides",
    [
        {"kind": "http"},
        {"tokens_in": -1},
        {"tokens_out": -1},
        {"latency_ms": -1},
        {"cost_usd": -0.01},
        {"id": ""},
        {"run_id": ""},
        {"ts": "yesterday"},
    ],
)
def test_span_schema_rejects_bad_fields(overrides):
    with pytest.raises(ValueError):
        validate_span(_span(**overrides))


def test_store_roundtrip_is_one_json_object_per_line(tmp_path):
    path = tmp_path / "trace.jsonl"
    store = TraceStore(path)
    store.write(_span())
    store.close()
    lines = path.read_text().splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["record"] == "span"
    assert payload["kind"] == "model"
    assert payload["run_id"] == "run1"
