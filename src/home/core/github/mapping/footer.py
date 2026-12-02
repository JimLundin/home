from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import tomlkit
from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel, Field, RootModel

from home.core.backend.root import RUST_WHITESPACE, debug_quoted
from home.core.decoding import Invalid, TomlValue, decode_toml
from home.core.flow.findings import Finding
from home.core.flow.root import toml_time
from home.core.github.configuration import Configuration, FieldSource
from home.core.github.mapping.read import Reading, problem
from home.core.issue.body import footer
from home.core.issue.document import relation_value, targets
from home.core.issue.model import Bool, Datum, Text, Texts
from home.core.issue_ids import IssueKey
from home.core.refusal import Refused
lazy from home.core.ids import ProjectId
lazy from home.core.tracker import Ids

if TYPE_CHECKING:
    from home.core.flow.vocabulary import Relation

FOOTER = "project-data"

SCHEMA = "schema"

RELATIONS = "relations"

SUPPORTED_SCHEMA = 1

DATUM_EXPECTED = "text, a list of text, true or false, or a time"


class FooterDocument(
    BaseModel, frozen=True, extra="forbid", populate_by_name=True
):
    schema_: int = Field(alias=SCHEMA)
    operation: str | None = None
    fields: Mapping[str, TomlValue] = Field(default_factory=dict)
    relations: Mapping[str, TomlValue] = Field(default_factory=dict)


class FooterTable(RootModel[Mapping[str, TomlValue]], frozen=True):
    pass


@dataclass(frozen=True, slots=True)
class Footer:
    human: str
    fields: FrozenOrderedDict[str, Datum] = field(
        default_factory=FrozenOrderedDict[str, Datum]
    )
    links: FrozenOrderedDict[str, FrozenList[IssueKey]] = field(
        default_factory=FrozenOrderedDict[str, FrozenList[IssueKey]]
    )
    findings: FrozenList[Finding] = field(default_factory=FrozenList[Finding])


def _described(value: TomlValue) -> str:
    match value:
        case bool():
            return f"boolean `{str(value).lower()}`"
        case int():
            return f"integer `{value}`"
        case float():
            return f"floating point `{value}`"
        case Mapping():
            return "map"
        case _:
            return "sequence"


def _datum(value: TomlValue) -> Datum | Refused:
    match value:
        case bool():
            return Bool(value)
        case str():
            return Text(value)
        case [*items]:
            texts = FrozenList(item for item in items if isinstance(item, str))
            if len(texts) == len(items):
                return Texts(texts)
            odd = next(item for item in items if not isinstance(item, str))
            return Refused(
                f"invalid type: {_described(odd)}, expected a string"
            )
        case int() | float() | Mapping():
            return Refused(
                f"invalid type: {_described(value)}, expected {DATUM_EXPECTED}"
            )
        case _:
            return Text(toml_time(value))


def _metadata_names(config: Configuration) -> FrozenList[str]:
    return FrozenList(
        mapping.name
        for mapping in config.fields
        if mapping.source is FieldSource.METADATA
    )


def _fields_read(
    named: Mapping[str, TomlValue], config: Configuration, subject: str
) -> tuple[FrozenOrderedDict[str, Datum], FrozenList[Finding]]:
    metadata = _metadata_names(config)
    found: list[tuple[str, Datum]] = []
    findings: list[Finding] = []
    for name, value in sorted(named.items()):
        if name not in metadata:
            findings.append(
                problem(
                    subject,
                    f"field {debug_quoted(name)} has no project-data mapping",
                )
            )
            continue
        datum = _datum(value)
        if isinstance(datum, Refused):
            findings.append(
                problem(subject, f"field {debug_quoted(name)}: {datum.reason}")
            )
        else:
            found.append((name, datum))
    return FrozenOrderedDict(found), FrozenList(findings)


def _relation_entry(
    name: str, value: TomlValue, reading: Reading
) -> FrozenList[IssueKey] | Refused:
    match reading.flow.relation(name):
        case (relation, False):
            reached = targets(relation, value, reading.project, reading.ids)
            match reached:
                case Refused(reason):
                    return Refused(f"relation {debug_quoted(name)}: {reason}")
                case _:
                    return reached
        case _:
            return Refused(f"no relation is called {debug_quoted(name)}")


def _relations_read(
    named: Mapping[str, TomlValue], reading: Reading
) -> tuple[FrozenOrderedDict[str, FrozenList[IssueKey]], FrozenList[Finding]]:
    found: list[tuple[str, FrozenList[IssueKey]]] = []
    findings: list[Finding] = []
    for name, value in sorted(named.items()):
        entry = _relation_entry(name, value, reading)
        if isinstance(entry, Refused):
            findings.append(problem(reading.subject, entry.reason))
        else:
            found.append((name, entry))
    return FrozenOrderedDict(found), FrozenList(findings)


def _unreadable(human: str, subject: str, message: str) -> Footer:
    return Footer(human, findings=FrozenList((problem(subject, message),)))


def _document_read(human: str, data: str, reading: Reading) -> Footer:
    document = decode_toml(data, FooterDocument)
    if isinstance(document, Invalid):
        return _unreadable(
            human, reading.subject, f"invalid project-data: {document.reason}"
        )
    if document.schema_ != SUPPORTED_SCHEMA:
        return _unreadable(
            human,
            reading.subject,
            f"unsupported project-data schema {document.schema_}",
        )
    fields, field_findings = _fields_read(
        document.fields, reading.config, reading.subject
    )
    links, link_findings = _relations_read(document.relations, reading)
    return Footer(human, fields, links, field_findings + link_findings)


def footer_read(text: str, reading: Reading) -> Footer:
    match footer(text, FOOTER):
        case None:
            return Footer(text)
        case Refused(reason):
            return _unreadable(text, reading.subject, reason)
        case (human, data):
            return _document_read(human, data, reading)


def _split(text: str) -> tuple[str, Mapping[str, TomlValue]] | Refused:
    match footer(text, FOOTER):
        case None:
            return text, {}
        case Refused() as refused:
            return refused
        case (human, data):
            table = decode_toml(data, FooterTable)
            if isinstance(table, Invalid):
                return Refused(table.reason)
            return human, table.root


def _current(
    relations: Mapping[str, TomlValue],
    relation: Relation,
    project: ProjectId,
    ids: Ids,
) -> FrozenList[IssueKey] | Refused:
    if relation.name not in relations:
        return FrozenList()
    return targets(relation, relations.get(relation.name, ""), project, ids)


def _rendered(kept: str, document: Mapping[str, TomlValue]) -> str:
    if all(key == SCHEMA for key in document):
        return kept
    data = tomlkit.dumps(dict(document), sort_keys=True)
    gap = "" if not kept else "\n\n"
    return f"{kept}{gap}```{FOOTER}\n{data}```\n"


def _held_relations(
    held: Mapping[str, TomlValue],
) -> Mapping[str, TomlValue] | Refused:
    match held.get(RELATIONS, {}):
        case Mapping() as relations:
            return relations
        case _:
            return Refused("relations is not a table")


def _related(
    split: tuple[str, Mapping[str, TomlValue]],
    relation: Relation,
    project: ProjectId,
    ids: Ids,
    wanted: FrozenList[IssueKey],
) -> str | Refused | None:
    human, held = split
    held_relations = _held_relations(held)
    if isinstance(held_relations, Refused):
        return held_relations
    current = _current(held_relations, relation, project, ids)
    if isinstance(current, Refused):
        return current
    if current == wanted:
        return None
    others = {
        name: value
        for name, value in held_relations.items()
        if name != relation.name
    }
    relations = (
        {
            **others,
            relation.name: relation_value(
                many=relation.many, keys=wanted, origin=project
            ),
        }
        if wanted
        else others
    )
    document = {
        SCHEMA: SUPPORTED_SCHEMA,
        **{name: value for name, value in held.items() if name != RELATIONS},
        **({RELATIONS: relations} if relations else {}),
    }
    return _rendered(human.rstrip(RUST_WHITESPACE), document)


def relate(
    text: str,
    relation: Relation,
    project: ProjectId,
    ids: Ids,
    wanted: FrozenList[IssueKey],
) -> str | Refused | None:
    match _split(text):
        case Refused() as refused:
            return refused
        case split:
            return _related(split, relation, project, ids, wanted)
