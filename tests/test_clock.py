from datetime import timedelta

from home.core.clock import (
    U64_MAX,
    UnixMillis,
    UnixSecs,
    elapsed_since,
    millis,
    millis_since_epoch,
    secs,
    secs_since_epoch,
    subsec_millis,
)


def test_a_millisecond_clock_reads_as_its_whole_seconds() -> None:
    assert [secs(UnixMillis(at)) for at in (0, 1_999, 2_000)] == [
        UnixSecs(0),
        UnixSecs(1),
        UnixSecs(2),
    ]


def test_a_millisecond_clock_keeps_the_milliseconds_past_its_second() -> None:
    assert [subsec_millis(UnixMillis(at)) for at in (2_000, 1_999)] == [0, 999]


def test_a_second_clock_reads_as_milliseconds_and_saturates() -> None:
    assert [millis(UnixSecs(3)), millis(UnixSecs(U64_MAX))] == [
        UnixMillis(3_000),
        UnixMillis(U64_MAX),
    ]


def test_a_clock_is_read_from_the_time_since_the_epoch() -> None:
    since = timedelta(milliseconds=1_795_348_800_250)
    assert secs_since_epoch(since) == UnixSecs(1_795_348_800)
    assert millis_since_epoch(since) == UnixMillis(1_795_348_800_250)
    assert millis_since_epoch(timedelta.max) == UnixMillis(
        timedelta.max // timedelta(milliseconds=1)
    )


def test_the_time_since_an_earlier_second_is_never_negative() -> None:
    assert [
        elapsed_since(UnixSecs(130), UnixSecs(100)),
        elapsed_since(UnixSecs(50), UnixSecs(100)),
    ] == [timedelta(seconds=30), timedelta()]
