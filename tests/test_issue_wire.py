from ordered import FrozenList, FrozenOrderedDict

from home.core.clock import UnixMillis
from home.core.flow.findings import Finding
from home.core.flow.vocabulary import Severity
from home.core.ids import ProjectId
from home.core.issue.body import body_of
from home.core.issue.model import (
    Bool,
    ChecklistItem,
    Entry,
    Issue,
    Note,
    NoteEvent,
    Section,
    Stage,
    Status,
    Text,
    Texts,
)
from home.core.issue.observation import (
    Deleted,
    Invalid,
    Locator,
    Observation,
    Unavailable,
    Unreadable,
    Valid,
)
from home.core.issue.wire import listing, shown
from home.core.issue_ids import IssueId, IssueKey

PROJECT = ProjectId("7r5n23")

OTHER = ProjectId("a1fa00")


def issue() -> Issue:
    return Issue(
        IssueId("7"),
        PROJECT,
        UnixMillis(5),
        "Title",
        "task",
        "open",
        "idea",
        FrozenOrderedDict({
            "flag": Bool(flag=True),
            "labels": Texts(FrozenList(("a", "b"))),
            "priority": Text("high"),
        }),
        FrozenOrderedDict({
            "blocked_by": FrozenList((IssueKey(OTHER, IssueId("3")),))
        }),
        "Plain.",
        FrozenList((Section("Why", "Because."),)),
        FrozenList((ChecklistItem(done=True, text="done"),)),
        FrozenList((
            Entry("2024-01-01T00:00:00Z", "me", NoteEvent(), "hi"),
            Entry(None, None, Stage("a", "b"), "x"),
            Entry(None, None, Status("c", "d"), "y"),
        )),
        FrozenList((Note("n1", "me", UnixMillis(6), "said"),)),
        "branch",
        FrozenList(),
    )


def unreadable() -> Unreadable:
    return Unreadable(IssueId("9"), PROJECT, "T", None, None, "gone")


VALID = Observation(
    Valid(issue(), body_of("\nPlain.\n")),
    Locator("o/r", "https://x.test/7", FrozenOrderedDict({"number": "7"})),
    "rev",
    FrozenList((Finding(Severity.WARN, "7", "careful"),)),
    FrozenList((Finding(Severity.ERROR, None, "broken"),)),
)

BARE = Observation(Invalid(unreadable()))

VALID_JSON = """{
      "state": {
        "Valid": {
          "issue": {
            "id": "7",
            "project": "7r5n23",
            "created": 5,
            "title": "Title",
            "kind": "task",
            "status": "open",
            "stage": "idea",
            "fields": {
              "flag": true,
              "labels": [
                "a",
                "b"
              ],
              "priority": "high"
            },
            "links": {
              "blocked_by": [
                {
                  "project": "a1fa00",
                  "id": "3"
                }
              ]
            },
            "body": "Plain.",
            "sections": [
              {
                "heading": "Why",
                "text": "Because."
              }
            ],
            "checklist": [
              {
                "done": true,
                "text": "done"
              }
            ],
            "log": [
              {
                "at": "2024-01-01T00:00:00Z",
                "by": "me",
                "event": "Note",
                "text": "hi"
              },
              {
                "at": null,
                "by": null,
                "event": {
                  "Stage": {
                    "from": "a",
                    "to": "b"
                  }
                },
                "text": "x"
              },
              {
                "at": null,
                "by": null,
                "event": {
                  "Status": {
                    "from": "c",
                    "to": "d"
                  }
                },
                "text": "y"
              }
            ],
            "notes": [
              {
                "id": "n1",
                "author": "me",
                "created": 6,
                "text": "said"
              }
            ],
            "branch": "branch"
          },
          "body": "\\nPlain.\\n"
        }
      },
      "locator": {
        "repository": "o/r",
        "url": "https://x.test/7",
        "addresses": {
          "number": "7"
        }
      },
      "revision": "rev",
      "findings": [
        {
          "severity": "warn",
          "subject": "7",
          "message": "careful"
        }
      ],
      "flow_findings": [
        {
          "severity": "error",
          "subject": null,
          "message": "broken"
        }
      ]
    }"""

BARE_JSON = """{
      "state": {
        "Invalid": {
          "id": "9",
          "project": "7r5n23",
          "title": "T",
          "body": null,
          "created": null,
          "reason": "gone"
        }
      },
      "locator": null,
      "revision": null,
      "findings": [],
      "flow_findings": []
    }"""


def test_a_listing_prints_every_record_pretty_with_a_trailing_newline() -> None:
    expected = f'{{\n  "records": [\n    {VALID_JSON}\n  ]\n}}\n'
    assert listing(FrozenList((VALID,))) == expected


def test_an_empty_listing_prints_an_empty_array() -> None:
    assert listing(FrozenList()) == '{\n  "records": []\n}\n'


def test_a_shown_record_prints_the_observation_with_no_canvases_key() -> None:
    text = shown(VALID)
    shifted = VALID_JSON.replace("\n  ", "\n")
    assert text == f'{{\n  "record": {shifted}\n}}\n'
    assert "canvases" not in text


def test_unreadable_states_are_externally_tagged() -> None:
    assert listing(FrozenList((BARE,))) == (
        f'{{\n  "records": [\n    {BARE_JSON}\n  ]\n}}\n'
    )
    for state, tag in (
        (Unavailable(unreadable()), "Unavailable"),
        (Deleted(unreadable()), "Deleted"),
    ):
        assert f'"{tag}": {{' in shown(Observation(state))
