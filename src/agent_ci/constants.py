HIGH_VALUE_CENTS = 50_000
ESCALATION_QUEUE = "refunds-review"
REFERENCE_MODEL = "google/gemini-2.5-flash-lite"
SWAP_MODELS = (
    "openai/gpt-4o-mini",
    "meta-llama/llama-3.1-8b-instruct",
    "amazon/nova-micro-v1",
    "mistralai/mistral-nemo",
)
ALPHA = 0.05
PRIMARY_K = 5
SPEND_CAP_USD = 5.0
CONTEXT_LIMITS = (80, 120, 180, 240)
EPOCH = "2026-01-01T00:00:00.000Z"
