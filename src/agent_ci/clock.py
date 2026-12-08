from datetime import datetime, timedelta, timezone

from agent_ci.constants import EPOCH


def format_ts(moment: datetime) -> str:
    utc = moment.astimezone(timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


class ManualClock:
    def __init__(self):
        self._epoch = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self._ms = 0

    def reset(self) -> None:
        self._ms = 0

    def advance(self, ms: int) -> None:
        self._ms += int(ms)

    def monotonic_ms(self) -> int:
        return self._ms

    def now(self) -> datetime:
        return self._epoch + timedelta(milliseconds=self._ms)

    def format(self) -> str:
        return format_ts(self.now())


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def monotonic_ms(self) -> int:
        import time

        return int(time.monotonic() * 1000)

    def format(self) -> str:
        return format_ts(self.now())

    def advance(self, ms: int) -> None:
        return None

    def reset(self) -> None:
        return None


def parse_epoch() -> str:
    return EPOCH
