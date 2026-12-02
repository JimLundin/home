from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from ordered import FrozenList

from home.core import layout
from home.core.decoding import Invalid, TomlValue, decode_toml
from home.core.flow.root import decoded
from home.core.project import Listing, tabled
from home.core.refusal import Refused
lazy from home.core.flow.vocabulary import Flow


@dataclass(frozen=True, slots=True)
class Configuration:
    home_file: str | Refused
    retired: FrozenList[str] = field(default_factory=FrozenList[str])


@dataclass(frozen=True, slots=True)
class Configured:
    flow: Flow | Refused
    projects: Listing


def _tables(projects: TomlValue | None) -> Listing:
    match projects:
        case None:
            return Listing()
        case Mapping():
            return tabled(dict(sorted(projects.items())))
        case _:
            return Listing(
                problems=FrozenList((
                    f"{layout.HOME_FILE}: {layout.PROJECTS} is not a table of projects by id",
                ))
            )


def _flow(table: Mapping[str, TomlValue], projects: Listing) -> Flow | Refused:
    shared = decoded({
        key: value for key, value in table.items() if key != layout.PROJECTS
    })
    if isinstance(shared, Refused):
        return shared
    return replace(shared, boards=projects.boards)


def _home_file(text: str | Refused) -> Configured:
    if isinstance(text, Refused):
        return Configured(text, Listing())
    table = decode_toml(text, Mapping[str, TomlValue])
    if isinstance(table, Invalid):
        return Configured(Refused(table.reason), Listing())
    projects = _tables(table.get(layout.PROJECTS))
    return Configured(
        _flow(table, projects), replace(projects, boards=FrozenList())
    )


def read(configuration: Configuration) -> Configured:
    configured = _home_file(configuration.home_file)
    flow = (
        Refused(f"{layout.HOME_FILE}: {configured.flow.reason}")
        if isinstance(configured.flow, Refused)
        else configured.flow
    )
    projects = replace(
        configured.projects,
        problems=FrozenList((
            *configured.projects.problems,
            *(layout.retired(path) for path in configuration.retired),
        )),
    )
    return Configured(flow, projects)
