import pytest

from agent_ci.pricing import PriceTable


def test_cost_is_dollars_per_million_tokens():
    prices = PriceTable({"m": (1.0, 2.0)})
    assert prices.cost("m", 1_000_000, 500_000) == pytest.approx(2.0)
    assert prices.cost("m", 0, 0) == 0.0


def test_unknown_model_raises():
    prices = PriceTable({"m": (1.0, 2.0)})
    with pytest.raises(KeyError):
        prices.cost("missing", 10, 10)


def test_default_table_prices_the_reference_and_the_swaps():
    from agent_ci.constants import REFERENCE_MODEL, SWAP_MODELS
    from agent_ci.pricing import DEFAULT_PRICES

    prices = PriceTable(DEFAULT_PRICES)
    assert prices.cost(REFERENCE_MODEL, 1_000_000, 0) == pytest.approx(0.10)
    assert prices.cost(REFERENCE_MODEL, 0, 1_000_000) == pytest.approx(0.40)
    for model_id, pin, pout in (
        ("openai/gpt-4o-mini", 0.15, 0.60),
        ("meta-llama/llama-3.1-8b-instruct", 0.05, 0.08),
        ("amazon/nova-micro-v1", 0.035, 0.140),
        ("mistralai/mistral-nemo", 0.029, 0.030),
    ):
        assert model_id in SWAP_MODELS
        assert prices.cost(model_id, 1_000_000, 0) == pytest.approx(pin)
        assert prices.cost(model_id, 0, 1_000_000) == pytest.approx(pout)
