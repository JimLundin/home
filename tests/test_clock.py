from home.core.clock import UnixMillis, UnixSecs, secs, subsec_millis


def test_a_millisecond_clock_reads_as_its_whole_seconds() -> None:
    assert [secs(UnixMillis(at)) for at in (0, 1_999, 2_000)] == [
        UnixSecs(0),
        UnixSecs(1),
        UnixSecs(2),
    ]


def test_a_millisecond_clock_keeps_the_milliseconds_past_its_second() -> None:
    assert [subsec_millis(UnixMillis(at)) for at in (2_000, 1_999)] == [0, 999]
