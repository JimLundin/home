from dataclasses import dataclass
from datetime import timedelta

MILLIS_PER_SEC = 1000

U64_MAX = 2**64 - 1

ONE_SECOND = timedelta(seconds=1)

ONE_MILLISECOND = timedelta(milliseconds=1)


@dataclass(frozen=True, order=True, slots=True)
class UnixSecs:
    value: int


@dataclass(frozen=True, order=True, slots=True)
class UnixMillis:
    value: int


def secs_since_epoch(since: timedelta) -> UnixSecs:
    return UnixSecs(since // ONE_SECOND)


def millis_since_epoch(since: timedelta) -> UnixMillis:
    return UnixMillis(min(since // ONE_MILLISECOND, U64_MAX))


def millis(secs: UnixSecs) -> UnixMillis:
    return UnixMillis(min(secs.value * MILLIS_PER_SEC, U64_MAX))


def elapsed_since(secs: UnixSecs, earlier: UnixSecs) -> timedelta:
    return timedelta(seconds=max(secs.value - earlier.value, 0))


def secs(moment: UnixMillis) -> UnixSecs:
    return UnixSecs(moment.value // MILLIS_PER_SEC)


def subsec_millis(moment: UnixMillis) -> int:
    return moment.value % MILLIS_PER_SEC
