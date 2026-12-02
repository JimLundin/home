from home.core.issue.tracking import ReadFailure


def test_every_read_failure_says_what_went_wrong() -> None:
    assert [str(failure) for failure in ReadFailure] == [
        "invalid tracker configuration",
        "host credential is missing",
        "host credential has expired",
        "host credential store is unavailable",
        "tracker refused authentication",
        "tracker denied permission",
        "tracker rate limited the request",
        "issue or tracker unavailable or inaccessible",
        "issue was deleted",
        "issue identity or repository changed",
        "tracker returned an invalid response",
    ]
