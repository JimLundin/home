from dataclasses import replace
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.clock import UnixMillis
from home.core.flow.root import load as load_flow
from home.core.flow.vocabulary import Flow, Severity
from home.core.github.access import Repositories
from home.core.github.configuration import Configuration, load
from home.core.github.mapping.read import Reading
from home.core.github.mapping.root import observe
from home.core.github.native import Record
from home.core.github.number import ISSUER
from home.core.ids import ProjectId
from home.core.issue.native import NativeIssue
from home.core.issue.observation import Locator, Observation, Valid
from home.core.issue_ids import IssueId
from home.core.tracker import Ids
lazy from home.core.issue.model import Issue

FLOW_PATH = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
)

HERE = ProjectId("000071")

OTHER = ProjectId("000001")

REMOTE = ProjectId("hyn162")


def flow_of(text: str = "") -> Flow:
    source = FLOW_PATH.read_text()
    loaded = load_flow(source.replace("[[kind]]", text + "[[kind]]", 1))
    assert isinstance(loaded, Flow)
    return loaded


def configured(flow: Flow, options: str = "") -> Configuration:
    loaded = load(options, flow, HERE)
    assert isinstance(loaded, Configuration)
    return loaded


def record(
    body: str = "## What\nRead this\n\n## Checklist\n- [x] Finished",
) -> Record:
    return Record(
        IssueId("42"),
        Locator("owner/repo", None),
        UnixMillis(1000),
        NativeIssue(
            "Edited in GitHub",
            None,
            body,
            FrozenList(["Customer report"]),
            open=True,
            reason=None,
        ),
        None,
        FrozenList(),
    )


def with_native(
    input_record: Record,
    labels: FrozenList[str] | None = None,
    held: FrozenOrderedDict[str, str] | None = None,
    **native: object,
) -> Record:
    changed = replace(input_record.native, **native)
    if labels is not None:
        changed = replace(changed, labels=labels)
    if held is not None:
        changed = replace(changed, board=held)
    return replace(input_record, native=changed)


def ids() -> Ids:
    return Ids().with_(HERE, ISSUER).with_(OTHER, ISSUER)


def read(
    input_record: Record, options: str = "", flow: Flow | None = None
) -> Observation:
    used = flow if flow is not None else flow_of()
    return observe(
        Reading(used, configured(used, options), ids(), Repositories(), HERE),
        input_record,
    )


def editable(observation: Observation) -> Issue:
    match observation.state:
        case Valid(issue, _):
            return issue
        case _:
            raise AssertionError(observation)


def errors(observation: Observation) -> list[str]:
    return [
        finding.message
        for finding in observation.findings
        if finding.severity is Severity.ERROR
    ]


def body_text(observation: Observation) -> str:
    body = observation.body()
    return body.text() if body is not None else ""
