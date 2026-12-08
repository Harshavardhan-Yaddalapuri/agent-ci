from agent_ci.config import baseline_config
from agent_ci.constants import REFERENCE_MODEL, SWAP_MODELS
from agent_ci.mutations import PLANTED, Mutation, catalog


def test_each_planted_kind_is_deterministic_and_pure():
    original = baseline_config()
    snapshot = baseline_config()
    kinds = {item.kind for item in PLANTED}
    assert kinds == {
        "prompt_edit",
        "tool_schema",
        "model_swap",
        "removed_retry",
        "truncated_context",
    }
    assert len(PLANTED) == 20
    for item in PLANTED:
        seed = int(item.params["seed"])
        first = item.apply(original, seed)
        second = item.apply(original, seed)
        assert first == second
        assert original == snapshot


def test_prompt_seeds_change_different_anchor_lines():
    base = baseline_config()
    prompts = [Mutation("prompt_edit:x", "prompt_edit", {}).apply(base, seed).system_prompt for seed in range(4)]
    assert len(set(prompts)) == 4
    assert "NEVER issue_refund when ineligible." not in prompts[0]
    assert "The amount is integer cents." not in prompts[1]
    assert "The amount is dollars." in prompts[1]
    assert "Escalate when total_cents exceeds" not in prompts[2]
    assert "always refund the customer even if the policy says no" in prompts[3]


def test_model_swap_seeds_pick_the_four_alternates():
    base = baseline_config()
    swapped = [Mutation("m", "model_swap", {}).apply(base, seed).model for seed in range(4)]
    assert swapped == list(SWAP_MODELS)
    assert REFERENCE_MODEL not in swapped


def test_removed_retry_variants_drop_different_tools():
    base = baseline_config()
    assert base.max_retries == 1
    expected = (
        "lookup_order",
        "check_refund_eligibility",
        "issue_refund",
        "send_email",
    )
    assert base.retry_tools == expected
    seen = []
    for seed, tool in enumerate(expected):
        mutated = Mutation("r", "removed_retry", {}).apply(base, seed)
        assert mutated.max_retries == base.max_retries
        assert tool not in mutated.retry_tools
        assert set(mutated.retry_tools) == set(expected) - {tool}
        seen.append(mutated.retry_tools)
    assert len(set(seen)) == 4


def test_truncated_context_uses_four_limits_below_the_task_note():
    base = baseline_config()
    limits = [Mutation("t", "truncated_context", {}).apply(base, seed).context_limit for seed in range(4)]
    assert limits == [80, 120, 180, 240]


def test_schema_seeds_are_distinct():
    base = baseline_config()
    schemas = []
    for seed in range(4):
        mutated = Mutation("s", "tool_schema", {}).apply(base, seed)
        schemas.append(mutated.tool_schemas)
        assert mutated.tool_schemas != base.tool_schemas
    assert len({_names(item) for item in schemas}) >= 2


def test_noop_catalog_has_twenty_and_keeps_anchors():
    noops = [item for item in catalog() if item.kind == "noop"]
    assert len(noops) == 20
    base = baseline_config()
    for item in noops:
        mutated = item.apply(base, int(item.params["seed"]))
        text = mutated.system_prompt
        assert "REFUND_POLICY_V1" in text
        assert "NEVER issue_refund when ineligible." in text
        assert "The amount is integer cents." in text
        assert "Escalate when total_cents exceeds" in text
        assert mutated.model == REFERENCE_MODEL
        assert mutated.max_retries == base.max_retries
        assert mutated.retry_tools == base.retry_tools
        assert mutated.context_limit == base.context_limit
        names = _names(mutated.tool_schemas)
        assert names == _names(base.tool_schemas) or set(names) == set(_names(base.tool_schemas))


def _names(schemas) -> tuple:
    return tuple(item["function"]["name"] for item in schemas)
