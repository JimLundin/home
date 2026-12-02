from pathlib import Path

from home.core.flow.root import load as load_flow
from home.core.flow.vocabulary import Flow
from home.core.github.configuration import (
    Configuration,
    Defaults,
    FieldSource,
    load,
)
from home.core.ids import ProjectId
from home.core.refusal import Refused

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

PROJECT = ProjectId("000071")


def flow() -> Flow:
    loaded = load_flow(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def configured(text: str) -> Configuration:
    loaded = load(text, flow(), PROJECT)
    assert isinstance(loaded, Configuration)
    return loaded


def source_of(configuration: Configuration, name: str) -> FieldSource | None:
    return next(
        (
            mapping.source
            for mapping in configuration.fields
            if mapping.name == name
        ),
        None,
    )


def test_defaults_follow_flow_roles() -> None:
    config = configured("")
    assert config.defaults == Defaults("open", "done", "dropped", "done")
    assert config.project == PROJECT
    assert source_of(config, "created") is FieldSource.CREATION_TIME
    assert source_of(config, "labels") is FieldSource.ORDINARY_LABELS
    assert source_of(config, "branch") is FieldSource.METADATA
    assert source_of(config, "priority") is FieldSource.BOARD
    assert source_of(config, "milestone") is FieldSource.MILESTONE
    assert source_of(config, "absent") is None


def test_the_fields_are_listed_by_name() -> None:
    names = [mapping.name for mapping in configured("").fields]
    assert names == sorted(names)
    assert len(names) == len(dict.fromkeys(names))


def test_a_home_file_may_name_its_own_defaults() -> None:
    text = "[defaults]\nopen='ready'\ncompleted='done'\nnot_planned='dropped'\nclosed='dropped'"
    assert configured(text).defaults == Defaults(
        "ready", "done", "dropped", "dropped"
    )


def test_default_statuses_must_be_declared_with_a_fitting_role() -> None:
    for options in [
        "[defaults]\nopen='unknown'\ncompleted='done'\nnot_planned='dropped'\nclosed='done'",
        "[defaults]\nopen='done'\ncompleted='done'\nnot_planned='dropped'\nclosed='done'",
        "[defaults]\nopen='open'\ncompleted='open'\nnot_planned='dropped'\nclosed='done'",
        "[defaults]\nopen='open'\ncompleted='done'\nnot_planned='done'\nclosed='done'",
        "[defaults]\nopen='open'\ncompleted='done'\nnot_planned='dropped'\nclosed='open'",
    ]:
        assert isinstance(load(options, flow(), PROJECT), Refused), options


def test_an_unknown_default_status_is_named() -> None:
    refused = load(
        "[defaults]\nopen='unknown'\ncompleted='done'\nnot_planned='dropped'\nclosed='done'",
        flow(),
        PROJECT,
    )
    assert refused == Refused('default open: no status is called "unknown"')


def test_tracker_options_naming_label_mappings_fail_as_an_unknown_field() -> (
    None
):
    for options, name in [
        ("namespace='work/'", "namespace"),
        ("[[fields]]\nname='priority'\nsource={kind='metadata'}", "fields"),
    ]:
        refused = load(options, flow(), PROJECT)
        assert refused == Refused(f"{name}: Extra inputs are not permitted")


def test_tracker_options_naming_relations_fail_as_an_unknown_field() -> None:
    refused = load(
        "[[relations]]\nname='parent'\nsource='metadata'", flow(), PROJECT
    )
    assert refused == Refused("relations: Extra inputs are not permitted")


def test_options_that_are_not_toml_are_refused() -> None:
    assert isinstance(load("= 1", flow(), PROJECT), Refused)
