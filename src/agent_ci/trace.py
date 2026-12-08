import json
import os
import re
from dataclasses import asdict
from pathlib import Path

from agent_ci.types import Run, Score, Span

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


def money(value: float) -> float:
    return round(float(value), 10)


def canonical(payload) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def stable_hash(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode()).hexdigest()[:16]


def validate_span(span: Span) -> None:
    if span.kind not in {"model", "tool"}:
        raise ValueError("kind")
    if not span.id or not span.run_id:
        raise ValueError("id")
    if span.tokens_in < 0 or span.tokens_out < 0:
        raise ValueError("tokens")
    if span.latency_ms < 0 or span.cost_usd < 0:
        raise ValueError("cost")
    if not TS_RE.match(span.ts):
        raise ValueError("ts")


class TraceStore:
    def __init__(self, path):
        self.path = Path(path)
        self._lines: list[str] = []

    def write(self, span: Span) -> None:
        validate_span(span)
        self._lines.append(_line("span", span))

    def write_run(self, run: Run) -> None:
        self._lines.append(_line("run", run))

    def write_score(self, score: Score) -> None:
        self._lines.append(_line("score", score))

    def snapshot(self) -> list[str]:
        return list(self._lines)

    def extend(self, lines: list[str]) -> None:
        self._lines.extend(lines)

    def close(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text("".join(self._lines))
        os.replace(tmp, self.path)


def _line(record: str, item) -> str:
    payload = asdict(item)
    if "reasons" in payload:
        payload["reasons"] = list(payload["reasons"])
    if "forbidden_calls" in payload:
        payload["forbidden_calls"] = list(payload["forbidden_calls"])
    if "cost_usd" in payload:
        payload["cost_usd"] = money(payload["cost_usd"])
    payload["record"] = record
    return canonical(payload) + "\n"


def read_records(path) -> list[dict]:
    records = []
    text = Path(path).read_text()
    for line in text.splitlines():
        if line:
            records.append(json.loads(line))
    return records
