import threading


class SpendLedger:
    def __init__(self, cap_usd: float = 5.0):
        self.cap_usd = cap_usd
        self.total = 0.0
        self._lock = threading.Lock()

    def before_call(self) -> None:
        with self._lock:
            if self.total >= self.cap_usd:
                raise RuntimeError(f"spend cap reached at {self.total:.4f} USD")

    def add(self, amount: float) -> None:
        with self._lock:
            self.total += float(amount)
