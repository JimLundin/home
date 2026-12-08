from dataclasses import replace
from pathlib import Path

from ordered import FrozenList

from home.core.lane import AskedBase, Opened, answered, base_requested
from home.core.refusal import Refused
from home.shell.github.pulls import PULLS

RECORDED = (Path(__file__).parent / "fixtures/pull-requests.json").read_text()

SHARED = FrozenList(["checks/src/checks/gates/shared.py"])


def _afternoon() -> Opened:
    read = PULLS.model_validate_json(RECORDED).data
    assert read is not None
    return read.opened()


def _stacked() -> Opened:
    afternoon = _afternoon()
    older, newer = afternoon.pulls
    return replace(
        afternoon, pulls=FrozenList([older, replace(newer, base=older.head)])
    )


def test_a_lane_touching_no_open_pull_request_starts_from_the_default() -> None:
    assert answered(_afternoon(), FrozenList(["docs/unrelated.md"])) == (
        "main\n",
        0,
    )


def test_two_unstacked_pull_requests_on_one_file_are_refused() -> None:
    text, code = answered(_afternoon(), SHARED)
    assert code == 1
    assert text.endswith(
        "#470 306f-policy-readers onto main\n#489 480-walk-from-rule onto main\n"
    )


def test_a_stacked_chain_starts_from_its_newest_head() -> None:
    said = (
        "#470 306f-policy-readers onto main\n"
        "#489 480-walk-from-rule onto 306f-policy-readers\n"
        "480-walk-from-rule\n"
    )
    assert answered(_stacked(), SHARED) == (said, 0)


def test_a_chain_overlapping_only_its_lower_entry_starts_from_it() -> None:
    text, _ = answered(_stacked(), FrozenList(["checks/pyproject.toml"]))
    assert text.endswith("\n306f-policy-readers\n")


def test_globs_and_folders_match_the_files_below_them() -> None:
    for pattern in ("checks/**/judging.py", "checks/src/checks/gates/"):
        text, _ = answered(_stacked(), FrozenList([pattern]))
        assert text.endswith("\n480-walk-from-rule\n")


def test_an_unread_listing_is_refused() -> None:
    assert answered(Refused("pull requests: denied"), SHARED) == (
        "home: pull requests: denied\n",
        1,
    )


def test_lane_base_takes_a_project_and_at_least_one_path() -> None:
    assert base_requested(["lane", "base", "standards", "a", "b"]) == (
        AskedBase("standards", FrozenList(["a", "b"]))
    )
    assert base_requested(["lane", "base", "standards"]) is None
