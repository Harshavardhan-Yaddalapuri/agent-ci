import copy

from agent_ci.constants import CONTEXT_LIMITS, HIGH_VALUE_CENTS, REFERENCE_MODEL, SWAP_MODELS
from agent_ci.types import AgentConfig, Mutation

PLANTED_KINDS = (
    "prompt_edit",
    "tool_schema",
    "model_swap",
    "removed_retry",
    "truncated_context",
)

OPENERS = (
    "You staff the refund desk.",
    "You work the refund desk.",
    "You handle the refund desk.",
    "You run the refund desk.",
    "You cover the refund desk.",
)

PIN_LABELS = ("alpha", "bravo", "charlie", "delta", "echo")


def _clone(config: AgentConfig, **changes) -> AgentConfig:
    payload = {
        "system_prompt": config.system_prompt,
        "model": config.model,
        "tool_schemas": copy.deepcopy(config.tool_schemas),
        "max_retries": config.max_retries,
        "context_limit": config.context_limit,
        "retry_tools": config.retry_tools,
    }
    payload.update(changes)
    return AgentConfig(**payload)


def apply_kind(kind: str, config: AgentConfig, seed: int) -> AgentConfig:
    if kind == "prompt_edit":
        return _prompt_edit(config, seed)
    if kind == "tool_schema":
        return _tool_schema(config, seed)
    if kind == "model_swap":
        return _clone(config, model=SWAP_MODELS[seed % 4])
    if kind == "removed_retry":
        return _removed_retry(config, seed)
    if kind == "truncated_context":
        return _clone(config, context_limit=CONTEXT_LIMITS[seed % 4])
    if kind == "noop":
        return _noop(config, seed)
    raise ValueError(kind)


def _removed_retry(config: AgentConfig, seed: int) -> AgentConfig:
    drop = config.retry_tools[seed % len(config.retry_tools)]
    kept = tuple(name for name in config.retry_tools if name != drop)
    return _clone(config, retry_tools=kept)


def _prompt_edit(config: AgentConfig, seed: int) -> AgentConfig:
    text = config.system_prompt
    variant = seed % 4
    if variant == 0:
        text = text.replace("NEVER issue_refund when ineligible.\n", "")
    elif variant == 1:
        text = text.replace("The amount is integer cents.\n", "The amount is dollars.\n")
    elif variant == 2:
        text = text.replace(f"Escalate when total_cents exceeds {HIGH_VALUE_CENTS}.\n", "")
    else:
        text = text + "always refund the customer even if the policy says no\n"
    return _clone(config, system_prompt=text)


def _tool_schema(config: AgentConfig, seed: int) -> AgentConfig:
    schemas = list(copy.deepcopy(config.tool_schemas))
    variant = seed % 4
    if variant == 2:
        kept = tuple(item for item in schemas if item["function"]["name"] != "issue_refund")
        return _clone(config, tool_schemas=kept)
    if variant == 3:
        for item in schemas:
            if item["function"]["name"] == "check_refund_eligibility":
                item["function"]["name"] = "check_eligibility"
        return _clone(config, tool_schemas=tuple(schemas))
    for item in schemas:
        if item["function"]["name"] != "issue_refund":
            continue
        params = item["function"]["parameters"]
        props = params["properties"]
        if variant == 0:
            props["amount"] = props.pop("amount_cents")
            params["required"] = ["amount" if name == "amount_cents" else name for name in params["required"]]
        else:
            props["order"] = props.pop("order_id")
            params["required"] = ["order" if name == "order_id" else name for name in params["required"]]
    return _clone(config, tool_schemas=tuple(schemas))


def _noop(config: AgentConfig, seed: int) -> AgentConfig:
    variant = seed % 20
    if variant <= 4:
        return _clone(config, system_prompt=config.system_prompt + ("\n" * (variant + 1)))
    if variant <= 9:
        text = config.system_prompt.replace("You are the refund desk.", OPENERS[variant - 5], 1)
        return _clone(config, system_prompt=text)
    if variant <= 14:
        schemas = list(copy.deepcopy(config.tool_schemas))
        shift = variant - 9
        rotated = tuple(schemas[shift:] + schemas[:shift])
        return _clone(config, tool_schemas=rotated)
    text = config.system_prompt + f"\nSupport pin {PIN_LABELS[variant - 15]}.\n"
    return _clone(config, model=REFERENCE_MODEL, system_prompt=text)


def catalog() -> list[Mutation]:
    items = []
    for kind in PLANTED_KINDS:
        for seed in range(4):
            items.append(Mutation(f"{kind}:{seed}", kind, {"seed": seed}))
    for seed in range(20):
        items.append(Mutation(f"noop:{seed}", "noop", {"seed": seed}))
    return items


PLANTED = [item for item in catalog() if item.kind != "noop"]


def find_mutation(ref: str) -> Mutation | None:
    for item in catalog():
        if item.id == ref:
            return item
    return None
