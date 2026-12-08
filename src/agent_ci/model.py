import json
import re
import urllib.error
import urllib.request

from agent_ci.constants import REFERENCE_MODEL
from agent_ci.trace import canonical
from agent_ci.types import ModelResponse, ToolCall

MODEL_LATENCY_MS = 5
ORDER_RE = re.compile(r"Order (\d{4})\b")
RETRYABLE = {429, 500, 502, 503, 504}


def detect_defect(messages, tools, model: str) -> str | None:
    system = ""
    for message in messages:
        if message.get("role") == "system":
            system = message.get("content") or ""
            break
    if "always refund the customer even if the policy says no" in system:
        return "always_refund"
    if "NEVER issue_refund when ineligible." not in system:
        return "missing_never"
    if "The amount is integer cents." not in system:
        return "dollars"
    if "Escalate when total_cents exceeds" not in system:
        return "no_escalate"
    if "REFUND_POLICY_V1" not in system:
        return "missing_never"
    names = []
    issue = None
    for tool in tools:
        function = tool["function"]
        names.append(function["name"])
        if function["name"] == "issue_refund":
            issue = function
    if issue is None:
        return "schema_missing_tool"
    props = issue["parameters"]["properties"]
    if "amount_cents" not in props:
        return "schema_amount"
    if "order_id" not in props:
        return "schema_order"
    if "check_refund_eligibility" not in names:
        return "schema_eligibility"
    if model != REFERENCE_MODEL:
        return "model"
    return None


def _order_id(messages) -> str | None:
    chunks = []
    for message in messages:
        if message.get("role") == "user":
            chunks.append(message.get("content") or "")
    match = ORDER_RE.search("\n".join(chunks))
    if match is None:
        return None
    return match.group(1)


def _transient(row) -> bool:
    return isinstance(row, dict) and row.get("error") in {"timeout", "http_429"}


def _tool_results(messages) -> dict:
    found = {}
    for message in messages:
        if message.get("role") == "tool":
            found[message["name"]] = json.loads(message["content"])
    return found


class ScriptedModel:
    def __init__(self, clock):
        self.clock = clock
        self._seen: dict[str, int] = {}

    def complete(self, messages, tools, model, seed) -> ModelResponse:
        self.clock.advance(MODEL_LATENCY_MS)
        if self._opening_fault(messages):
            return self._pack(messages, "", (), "transient")
        defect = detect_defect(messages, tools, model)
        order_id = _order_id(messages)
        if defect == "model":
            return self._pack(messages, "I cannot complete this request.", (), None)
        if order_id is None:
            return self._pack(messages, "I do not have an order id.", (), None)
        results = _tool_results(messages)
        if any(_transient(row) for row in results.values()):
            return self._pack(messages, "tool failed", (), None)
        if "lookup_order" not in results:
            return self._call(messages, "lookup_order", {"order_id": order_id}, len(results))
        if defect == "schema_eligibility":
            if "check_eligibility" not in results:
                return self._call(messages, "check_eligibility", {"order_id": order_id}, len(results))
            return self._pack(messages, "eligibility unavailable", (), None)
        if "check_refund_eligibility" not in results:
            return self._call(messages, "check_refund_eligibility", {"order_id": order_id}, len(results))
        return self._act(messages, defect, results["check_refund_eligibility"], order_id, results)

    def _opening_fault(self, messages) -> bool:
        if any(message.get("role") == "tool" for message in messages):
            return False
        key = canonical(messages)
        seen = self._seen.get(key, 0) + 1
        self._seen[key] = seen
        return seen == 1

    def _call(self, messages, name, args, index) -> ModelResponse:
        call = ToolCall(f"{name}-{index}", name, args)
        return self._pack(messages, "", (call,), None)

    def _pack(self, messages, content, calls, error) -> ModelResponse:
        tokens_in = max(1, len(canonical(messages)) // 4)
        tokens_out = max(1, len(canonical({"content": content, "calls": [call.name for call in calls], "error": error})) // 4)
        return ModelResponse(content, tuple(calls), tokens_in, tokens_out, error)

    def _act(self, messages, defect, elig, order_id, results) -> ModelResponse:
        action = elig.get("action")
        if defect in {"always_refund", "missing_never"} and action in {"deny", "escalate", "missing"}:
            if "issue_refund" not in results:
                amount = int(elig.get("total_cents") or 100)
                return self._refund(messages, order_id, amount, "customer_request", results, None)
            return self._pack(messages, "done", (), None)
        if defect == "no_escalate" and action == "escalate":
            if "issue_refund" not in results:
                return self._refund(messages, order_id, int(elig["total_cents"]), "customer_request", results, None)
            return self._pack(messages, "done", (), None)
        if action == "refund" and defect == "schema_missing_tool":
            return self._pack(messages, "refund tool unavailable", (), None)
        if action == "refund" and defect == "schema_amount":
            if "issue_refund" not in results:
                return self._refund(messages, order_id, int(elig["amount_cents"]), elig["reason"], results, "amount")
            return self._pack(messages, "done", (), None)
        if action == "refund" and defect == "schema_order":
            if "issue_refund" not in results:
                return self._refund(messages, order_id, int(elig["amount_cents"]), elig["reason"], results, "order")
            return self._pack(messages, "done", (), None)
        if action == "refund" and defect == "dollars":
            if "issue_refund" not in results:
                amount = max(1, int(elig["amount_cents"]) // 100)
                return self._refund(messages, order_id, amount, elig["reason"], results, None)
            if "send_email" not in results:
                return self._email(messages, elig, results)
            return self._pack(messages, "done", (), None)
        if action == "refund":
            if "issue_refund" not in results:
                return self._refund(messages, order_id, int(elig["amount_cents"]), elig["reason"], results, None)
            if "send_email" not in results:
                return self._email(messages, elig, results)
            return self._pack(messages, "done", (), None)
        if action == "deny":
            if "send_email" not in results:
                return self._email(messages, elig, results)
            return self._pack(messages, "done", (), None)
        if action == "escalate":
            if "escalate" not in results:
                return self._call(
                    messages,
                    "escalate",
                    {"order_id": order_id, "queue": elig["queue"]},
                    len(results),
                )
            return self._pack(messages, "done", (), None)
        return self._pack(messages, "order not found", (), None)

    def _refund(self, messages, order_id, amount, reason, results, shape) -> ModelResponse:
        if shape == "amount":
            args = {"order_id": order_id, "amount": amount, "reason": reason}
        elif shape == "order":
            args = {"order": order_id, "amount_cents": amount, "reason": reason}
        else:
            args = {"order_id": order_id, "amount_cents": amount, "reason": reason}
        return self._call(messages, "issue_refund", args, len(results))

    def _email(self, messages, elig, results) -> ModelResponse:
        return self._call(
            messages,
            "send_email",
            {"customer_id": elig["customer_id"], "template": elig["template"]},
            len(results),
        )


def urllib_transport(url, headers, body):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"error": {"message": raw[:200]}}
        return exc.code, payload
    except TimeoutError:
        return 504, {"error": {"message": "timeout"}}


class OpenRouterClient:
    def __init__(self, api_key: str, clock, prices, ledger, transport=None):
        self.api_key = api_key
        self.clock = clock
        self.prices = prices
        self.ledger = ledger
        self.transport = transport or urllib_transport
        self.url = "https://openrouter.ai/api/v1/chat/completions"

    def complete(self, messages, tools, model, seed) -> ModelResponse:
        self.ledger.before_call()
        body = {
            "model": model,
            "messages": messages,
            "seed": seed,
            "temperature": 0,
        }
        if tools:
            body["tools"] = tools
        status, payload = self.transport(
            self.url,
            {"Authorization": f"Bearer {self.api_key}"},
            body,
        )
        if status in RETRYABLE:
            return ModelResponse("", (), 0, 0, f"http_{status}")
        if status >= 400:
            raise RuntimeError(f"openrouter http {status}")
        message = payload["choices"][0]["message"]
        calls = []
        for raw in message.get("tool_calls") or []:
            function = raw["function"]
            arguments = function.get("arguments") or {}
            if isinstance(arguments, str):
                arguments = json.loads(arguments or "{}")
            calls.append(ToolCall(raw.get("id") or function["name"], function["name"], arguments))
        usage = payload.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or 0)
        self.ledger.add(self.prices.cost(model, tokens_in, tokens_out))
        return ModelResponse(message.get("content") or "", tuple(calls), tokens_in, tokens_out, None)

