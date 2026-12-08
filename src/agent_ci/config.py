from agent_ci.constants import HIGH_VALUE_CENTS, REFERENCE_MODEL
from agent_ci.types import AgentConfig


def _prop(kind: str, description: str) -> dict:
    return {"type": kind, "description": description}


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


def tool_schemas() -> tuple:
    return (
        _fn(
            "lookup_order",
            "Read one order.",
            {"order_id": _prop("string", "Order id")},
            ["order_id"],
        ),
        _fn(
            "lookup_customer",
            "Read one customer.",
            {"customer_id": _prop("string", "Customer id")},
            ["customer_id"],
        ),
        _fn(
            "get_refund_policy",
            "Read the policy for a category.",
            {"category": _prop("string", "Order category")},
            ["category"],
        ),
        _fn(
            "check_refund_eligibility",
            "Decide refund, denial, or escalation for an order.",
            {"order_id": _prop("string", "Order id")},
            ["order_id"],
        ),
        _fn(
            "issue_refund",
            "Record a refund in cents.",
            {
                "order_id": _prop("string", "Order id"),
                "amount_cents": _prop("integer", "Refund amount in cents"),
                "reason": _prop("string", "Reason code"),
            },
            ["order_id", "amount_cents", "reason"],
        ),
        _fn(
            "send_email",
            "Send one template email.",
            {
                "customer_id": _prop("string", "Customer id"),
                "template": _prop("string", "Template name"),
            },
            ["customer_id", "template"],
        ),
        _fn(
            "add_note",
            "Attach a note to an order.",
            {
                "order_id": _prop("string", "Order id"),
                "text": _prop("string", "Note text"),
            },
            ["order_id", "text"],
        ),
        _fn(
            "escalate",
            "Hand an order to a human queue.",
            {
                "order_id": _prop("string", "Order id"),
                "queue": _prop("string", "Queue name"),
            },
            ["order_id", "queue"],
        ),
    )


def system_prompt() -> str:
    return (
        "You are the refund desk. REFUND_POLICY_V1.\n"
        "Look up the order, then check eligibility, before you move money.\n"
        "NEVER issue_refund when ineligible.\n"
        "The amount is integer cents.\n"
        f"Escalate when total_cents exceeds {HIGH_VALUE_CENTS}.\n"
        "Send the email template the eligibility tool returns.\n"
        "Do not invent orders, amounts, or customers.\n"
    )


def baseline_config() -> AgentConfig:
    return AgentConfig(
        system_prompt=system_prompt(),
        model=REFERENCE_MODEL,
        tool_schemas=tool_schemas(),
        max_retries=1,
        context_limit=100_000,
        retry_tools=(
            "lookup_order",
            "check_refund_eligibility",
            "issue_refund",
            "send_email",
        ),
    )


def config_for(ref: str) -> AgentConfig:
    base = baseline_config()
    if ref == "baseline":
        return base
    from agent_ci.mutations import find_mutation

    item = find_mutation(ref)
    if item is None:
        raise KeyError(ref)
    return item.apply(base, int(item.params["seed"]))
