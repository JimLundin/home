from home.core.issue.comment import (
    CommentCreate,
    CommentEdit,
    SendInvalid,
    SendRejected,
    SendUnknown,
    comment_body,
)
from home.core.issue.tracking import ReadFailure


def test_a_comment_write_carries_its_body() -> None:
    assert comment_body(CommentCreate("new")) == "new"
    assert comment_body(CommentEdit("7", "edited")) == "edited"


def test_a_send_failure_is_rejected_with_its_reason_or_invalid_or_unknown() -> (
    None
):
    assert SendRejected(ReadFailure.DELETED).failure is ReadFailure.DELETED
    assert SendInvalid() != SendUnknown()
