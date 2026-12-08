DEFAULT_PRICES = {
    "google/gemini-2.5-flash-lite": (0.10, 0.40),
    "openai/gpt-4o-mini": (0.15, 0.60),
    "meta-llama/llama-3.1-8b-instruct": (0.05, 0.08),
    "amazon/nova-micro-v1": (0.035, 0.140),
    "mistralai/mistral-nemo": (0.029, 0.030),
}


class PriceTable:
    def __init__(self, rows: dict):
        self._rows = dict(rows)

    def cost(self, model: str, tokens_in: int, tokens_out: int) -> float:
        if model not in self._rows:
            raise KeyError(model)
        price_in, price_out = self._rows[model]
        return (tokens_in * price_in + tokens_out * price_out) / 1_000_000
