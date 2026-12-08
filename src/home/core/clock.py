from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

MILLIS_PER_SEC = 1000

U64_MAX = 2**64 - 1

ONE_MILLISECOND = timedelta(milliseconds=1)


@dataclass(frozen=True, order=True, slots=True)
class UnixSecs:
    value: int


@dataclass(frozen=True, order=True, slots=True)
class UnixMillis:
    value: int


def secs(moment: UnixMillis) -> UnixSecs:
    return UnixSecs(moment.value // MILLIS_PER_SEC)


def subsec_millis(moment: UnixMillis) -> int:
    return moment.value % MILLIS_PER_SEC


def instant(moment: UnixMillis) -> datetime:
    return datetime.fromtimestamp(moment.value / MILLIS_PER_SEC, UTC)
