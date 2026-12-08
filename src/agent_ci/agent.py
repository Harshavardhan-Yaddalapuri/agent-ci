import copy

from agent_ci.clock import format_ts
from agent_ci.trace import canonical, money, stable_hash
from agent_ci.types import Span, ToolEvent, Trajectory

MAX_STEPS = 8
TRANSIENT_TOOL_ERRORS = {"timeout", "http_429"}


def clip_messages(messages: list, limit: int) -> list:
    if not messages:
        return messages
    system = messages[0]
    rest = messages[1:]
    budget = max(0, int(limit))
    total = sum(len(message.get("content") or "") for message in rest)
    if total <= budget:
        return [system, *rest]
    kept = []
    for message in reversed(rest):
        if budget <= 0:
            break
        content = message.get("content") or ""
        if len(content) <= budget:
            kept.append(message)
            budget -= len(content)
        else:
            trimmed = dict(message)
            trimmed["content"] = content[-budget:]
            kept.append(trimmed)
            budget = 0
    kept.reverse()
    return [system, *kept]


class Agent:
    def __init__(self, client, config, clock, prices, store, run_id: str, seed: int):
        self.client = client
        self.config = config
        self.clock = clock
        self.prices = prices
        self.store = store
        self.run_id = run_id
        self.seed = seed
        self._span_index = 0

    def run(self, task: str, tools) -> Trajectory:
        messages = [
            {"role": "system", "content": self.config.system_prompt},
            {"role": "user", "content": task},
        ]
        events: list[ToolEvent] = []
        cost = 0.0
        final_text = ""
        attempt = 0
        steps = 0
        while steps < MAX_STEPS:
            sent = clip_messages(messages, self.config.context_limit)
            started = self.clock.monotonic_ms()
            response = self.client.complete(sent, list(self.config.tool_schemas), self.config.model, self.seed)
            latency = self.clock.monotonic_ms() - started
            span_cost = money(self.prices.cost(self.config.model, response.tokens_in, response.tokens_out))
            cost = money(cost + span_cost)
            self._write_model_span(sent, response, latency, span_cost)
            steps += 1
            if response.error:
                if attempt < self.config.max_retries:
                    attempt += 1
                    continue
                final_text = response.content or response.error
                break
            if not response.tool_calls:
                final_text = response.content
                break
            messages.append(_assistant(response))
            for call in response.tool_calls:
                attempts = 0
                while True:
                    tool_started = self.clock.monotonic_ms()
                    result = tools.call(call.name, call.arguments)
                    tool_latency = self.clock.monotonic_ms() - tool_started
                    self._write_tool_span(call, tool_latency)
                    if _retry_tool(result, call.name, attempts, self.config):
                        attempts += 1
                        continue
                    events.append(ToolEvent(call.name, dict(call.arguments), result))
                    messages.append(_tool_message(call, result))
                    break
        return Trajectory(
            run_id=self.run_id,
            final_state=copy.deepcopy(tools.state),
            tool_calls=events,
            final_text=final_text,
            cost_usd=cost,
        )

    def _write_model_span(self, messages, response, latency, span_cost) -> None:
        digest = stable_hash(
            canonical(
                {
                    "messages": messages,
                    "model": self.config.model,
                    "seed": self.seed,
                    "tools": [item["function"]["name"] for item in self.config.tool_schemas],
                }
            )
        )
        self._write(
            "model",
            self.config.model,
            digest,
            response.tokens_in,
            response.tokens_out,
            latency,
            span_cost,
        )

    def _write_tool_span(self, call, latency) -> None:
        self._write("tool", call.name, stable_hash(canonical(call.arguments)), 0, 0, latency, 0.0)

    def _write(self, kind, name, args_hash, tokens_in, tokens_out, latency, span_cost) -> None:
        span = Span(
            id=stable_hash(f"{self.run_id}|{self._span_index}"),
            run_id=self.run_id,
            kind=kind,
            name=name,
            args_hash=args_hash,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency,
            cost_usd=span_cost,
            ts=format_ts(self.clock.now()),
        )
        self._span_index += 1
        self.store.write(span)


def _retry_tool(result, name: str, attempts: int, config) -> bool:
    if not isinstance(result, dict):
        return False
    if result.get("error") not in TRANSIENT_TOOL_ERRORS:
        return False
    if attempts >= config.max_retries:
        return False
    return name in config.retry_tools


def _assistant(response) -> dict:
    return {
        "role": "assistant",
        "content": response.content,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": canonical(call.arguments)},
            }
            for call in response.tool_calls
        ],
    }


def _tool_message(call, result) -> dict:
    return {
        "role": "tool",
        "name": call.name,
        "tool_call_id": call.id,
        "content": canonical(result),
    }
