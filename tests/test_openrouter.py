import json
import os

import pytest

from agent_ci.clock import ManualClock
from agent_ci.model import OpenRouterClient
from agent_ci.pricing import PriceTable
from agent_ci.spend import SpendLedger


def test_openrouter_parses_tool_calls_and_does_not_put_the_key_in_the_body():
    seen = {}

    def transport(url, headers, body):
        seen["url"] = url
        seen["headers"] = headers
        seen["body"] = body
        return 200, {
            "choices": [
                {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "lookup_order",
                                    "arguments": json.dumps({"order_id": "1001"}),
                                },
                            }
                        ],
                    }
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 8},
        }

    ledger = SpendLedger(cap_usd=5)
    client = OpenRouterClient(
        api_key="secret-key",
        clock=ManualClock(),
        prices=PriceTable({"google/gemini-2.5-flash-lite": (0.10, 0.40)}),
        ledger=ledger,
        transport=transport,
    )
    response = client.complete(
        [{"role": "user", "content": "Order 1001."}],
        [],
        "google/gemini-2.5-flash-lite",
        7,
    )
    assert response.error is None
    assert response.tool_calls[0].name == "lookup_order"
    assert response.tool_calls[0].arguments == {"order_id": "1001"}
    assert response.tokens_in == 20
    assert response.tokens_out == 8
    assert seen["headers"]["Authorization"] == "Bearer secret-key"
    assert "secret-key" not in json.dumps(seen["body"])
    assert ledger.total > 0


def test_openrouter_turns_a_rate_limit_into_a_model_error():
    def transport(url, headers, body):
        return 429, {"error": {"message": "slow down"}}

    client = OpenRouterClient(
        api_key="secret-key",
        clock=ManualClock(),
        prices=PriceTable({"m": (1.0, 1.0)}),
        ledger=SpendLedger(cap_usd=5),
        transport=transport,
    )
    response = client.complete([], [], "m", 1)
    assert response.error == "http_429"
    assert response.tool_calls == ()


def test_spend_cap_stops_another_live_call():
    calls = {"n": 0}

    def transport(url, headers, body):
        calls["n"] += 1
        return 200, {
            "choices": [{"message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 0},
        }

    ledger = SpendLedger(cap_usd=1.0)
    client = OpenRouterClient(
        api_key="secret-key",
        clock=ManualClock(),
        prices=PriceTable({"m": (1.0, 1.0)}),
        ledger=ledger,
        transport=transport,
    )
    client.complete([], [], "m", 1)
    with pytest.raises(RuntimeError):
        client.complete([], [], "m", 1)
    assert calls["n"] == 1


@pytest.mark.live
def test_live_openrouter_roundtrip_skipped_without_a_key():
    if not os.environ.get("OPENROUTER_API_KEY"):
        pytest.skip("OPENROUTER_API_KEY not set")
    from agent_ci.constants import REFERENCE_MODEL
    from agent_ci.pricing import DEFAULT_PRICES

    client = OpenRouterClient(
        api_key=os.environ["OPENROUTER_API_KEY"],
        clock=ManualClock(),
        prices=PriceTable(DEFAULT_PRICES),
        ledger=SpendLedger(cap_usd=5),
    )
    response = client.complete(
        [{"role": "user", "content": "Reply with the single word pong."}],
        [],
        REFERENCE_MODEL,
        0,
    )
    assert response.error is None
    assert response.tokens_in > 0
