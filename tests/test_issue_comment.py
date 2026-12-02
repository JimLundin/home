from home.core.issue.comment import SendInvalid, SendRejected, SendUnknown
from home.core.issue.tracking import ReadFailure


def test_a_send_failure_is_rejected_with_its_reason_or_invalid_or_unknown() -> (
    None
):
    assert SendRejected(ReadFailure.DELETED).failure is ReadFailure.DELETED
    assert SendInvalid() != SendUnknown()
