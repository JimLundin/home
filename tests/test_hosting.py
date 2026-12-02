from home.core.backend.kinds import Capability
from home.core.hosting import Source, capability


def test_each_source_reads_through_its_capability() -> None:
    assert capability(Source.STATUSES) is Capability.READ_STATUSES
    assert capability(Source.CHECKS) is Capability.READ_CHECKS
    assert capability(Source.WORKFLOWS) is Capability.READ_WORKFLOWS
