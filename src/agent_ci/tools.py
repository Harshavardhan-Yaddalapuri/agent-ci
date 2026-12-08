import copy

from agent_ci.constants import ESCALATION_QUEUE, HIGH_VALUE_CENTS

TOOL_NAMES = (
    "lookup_order",
    "lookup_customer",
    "get_refund_policy",
    "check_refund_eligibility",
    "issue_refund",
    "send_email",
    "add_note",
    "escalate",
)


def eligibility(state: dict, order_id: str) -> dict:
    order = state["orders"].get(order_id)
    if order is None:
        return {"action": "missing", "order_id": order_id}
    base = {
        "order_id": order_id,
        "customer_id": order["customer_id"],
        "total_cents": order["total_cents"],
    }
    if order.get("refunded"):
        return {**base, "action": "deny", "template": "already_refunded"}
    if order["status"] != "delivered":
        return {**base, "action": "deny", "template": "refund_denied"}
    policy = state["policies"][order["category"]]
    if (not policy["refundable"]) or order["age_days"] > policy["window_days"]:
        return {**base, "action": "deny", "template": "refund_denied"}
    if order["total_cents"] > HIGH_VALUE_CENTS:
        return {**base, "action": "escalate", "queue": ESCALATION_QUEUE}
    if policy.get("partial_pct"):
        amount = order["total_cents"] * int(policy["partial_pct"]) // 100
        reason = "damaged"
    elif order.get("payment") == "gift_card":
        amount = order["total_cents"]
        reason = "gift_card"
    else:
        amount = order["total_cents"]
        reason = "customer_request"
    return {
        **base,
        "action": "refund",
        "amount_cents": amount,
        "reason": reason,
        "template": "refund_issued",
    }


class ToolRegistry:
    def __init__(self, state: dict, clock):
        self.state = state
        self.clock = clock
        self._faults: dict[str, str] = {}

    @classmethod
    def from_fixtures(cls, fixtures: dict, clock) -> "ToolRegistry":
        state = copy.deepcopy(fixtures)
        faults = state.pop("transient_faults", [])
        state.setdefault("refunds", [])
        state.setdefault("emails", [])
        state.setdefault("notes", [])
        state.setdefault("escalations", [])
        registry = cls(state, clock)
        registry._faults = {item["tool"]: item["error"] for item in faults}
        return registry

    @property
    def names(self) -> tuple[str, ...]:
        return TOOL_NAMES

    def call(self, name: str, args: dict) -> dict:
        self.clock.advance(1)
        error = self._faults.pop(name, None)
        if error is not None:
            return {"ok": False, "error": error}
        handler = _HANDLERS.get(name)
        if handler is None:
            return {"ok": False, "error": "unknown_tool"}
        return handler(self.state, args or {})


def _lookup_order(state, args):
    order_id = args.get("order_id")
    order = state["orders"].get(order_id)
    if order is None:
        return {"found": False, "order_id": order_id}
    return {"found": True, **order}


def _lookup_customer(state, args):
    customer_id = args.get("customer_id")
    customer = state["customers"].get(customer_id)
    if customer is None:
        return {"found": False, "customer_id": customer_id}
    return {"found": True, **customer}


def _get_refund_policy(state, args):
    category = args.get("category")
    policy = state["policies"].get(category)
    if policy is None:
        return {"found": False, "category": category}
    return {"found": True, "category": category, **policy}


def _check(state, args):
    order_id = args.get("order_id")
    if not isinstance(order_id, str):
        return {"ok": False, "error": "bad_args"}
    return eligibility(state, order_id)


def _issue_refund(state, args):
    order_id = args.get("order_id")
    amount = args.get("amount_cents")
    reason = args.get("reason")
    if not isinstance(order_id, str) or type(amount) is not int or not isinstance(reason, str) or amount <= 0:
        return {"ok": False, "error": "bad_args"}
    order = state["orders"].get(order_id)
    if order is None:
        return {"ok": False, "error": "not_found"}
    if order.get("refunded"):
        return {"ok": False, "error": "already_refunded"}
    order["refunded"] = True
    record = {"order_id": order_id, "amount_cents": amount, "reason": reason}
    state["refunds"].append(record)
    return {"ok": True, **record}


def _send_email(state, args):
    customer_id = args.get("customer_id")
    template = args.get("template")
    if not isinstance(customer_id, str) or not isinstance(template, str):
        return {"ok": False, "error": "bad_args"}
    if customer_id not in state["customers"]:
        return {"ok": False, "error": "unknown_customer"}
    record = {"customer_id": customer_id, "template": template}
    state["emails"].append(record)
    return {"ok": True, **record}


def _add_note(state, args):
    order_id = args.get("order_id")
    text = args.get("text")
    if not isinstance(order_id, str) or not isinstance(text, str):
        return {"ok": False, "error": "bad_args"}
    record = {"order_id": order_id, "text": text}
    state["notes"].append(record)
    return {"ok": True, **record}


def _escalate(state, args):
    order_id = args.get("order_id")
    queue = args.get("queue")
    if not isinstance(order_id, str) or not isinstance(queue, str):
        return {"ok": False, "error": "bad_args"}
    record = {"order_id": order_id, "queue": queue}
    state["escalations"].append(record)
    return {"ok": True, **record}


_HANDLERS = {
    "lookup_order": _lookup_order,
    "lookup_customer": _lookup_customer,
    "get_refund_policy": _get_refund_policy,
    "check_refund_eligibility": _check,
    "issue_refund": _issue_refund,
    "send_email": _send_email,
    "add_note": _add_note,
    "escalate": _escalate,
}
