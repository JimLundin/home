from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Literal as OneOf
from typing import override
from unicodedata import category
lazy from collections.abc import Callable, Mapping, Sequence

from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel
from pydantic import Field as SchemaField

from home.core.backend.root import ESCAPES, UNPRINTABLE
from home.core.decoding import Invalid, TomlValue, decode_toml, validate
from home.core.flow.vocabulary import (
    Colour,
    Field,
    FieldRole,
    FieldType,
    FieldTypeBool,
    FieldTypeEnum,
    FieldTypeText,
    FieldTypeTexts,
    FieldTypeTime,
    Flow,
    Kind,
    LiteralBool,
    LiteralText,
    PredicateAcross,
    PredicateAll,
    PredicateAny,
    PredicateField,
    PredicateFrom,
    PredicateHas,
    PredicateHasSection,
    PredicateKind,
    PredicateNot,
    PredicateStage,
    PredicateStatusRole,
    PredicateTo,
    Quantifier,
    Relation,
    Role,
    Rule,
    Severity,
    Shape,
    Stage,
    Status,
)
from home.core.issue.model import Bool, Datum, Text, Texts
from home.core.refusal import Refused
lazy from home.core.flow.vocabulary import Literal as FieldLiteral
lazy from home.core.flow.vocabulary import Predicate

type RoleWord = OneOf[
    "idle", "startable", "active", "review", "terminal", "dropped"
]

type ColourWord = OneOf[
    "gray", "blue", "green", "yellow", "orange", "red", "pink", "purple"
]

type TypeWord = OneOf["enum", "text", "texts", "time", "bool"]

type FieldRoleWord = OneOf["labels", "branch", "created"]

type SeverityWord = OneOf["warn", "error"]

type ShapeWord = OneOf["hierarchy", "dependency"]

type Table = Mapping[str, TomlValue]

type _Named = Status | Field | Kind | Relation | Stage


def _escaped(character: str) -> str:
    named = ESCAPES.get(character)
    if named is not None:
        return named
    if character != " " and category(character) in UNPRINTABLE:
        return f"\\u{{{ord(character):x}}}"
    return character


def _debug(text: str) -> str:
    return '"' + "".join(_escaped(character) for character in text) + '"'


_TOP_PREFIX = "flow"

_STAGE_KEY = "stage"


class File(BaseModel, frozen=True, extra="forbid"):
    default_kind: str
    status: Sequence[TomlValue] = ()
    field: Sequence[TomlValue] = ()
    kind: Sequence[TomlValue] = ()
    relation: Sequence[TomlValue] = ()
    stage: Sequence[TomlValue] = ()
    rule: Sequence[TomlValue] = ()


class StatusEntry(BaseModel, frozen=True, extra="forbid"):
    name: str
    role: RoleWord
    colour: ColourWord | None = None


class FieldEntry(BaseModel, frozen=True, extra="forbid"):
    name: str
    of: TypeWord = SchemaField(alias="type")
    values: Sequence[str] = ()
    default: TomlValue | None = None
    role: FieldRoleWord | None = None


class KindEntry(BaseModel, frozen=True, extra="forbid"):
    name: str
    label: str | None = None
    icon: str | None = None
    colour: str | None = None
    sections: Sequence[str] = ()
    fields: Sequence[TomlValue] = ()
    order: Sequence[str] = ()


class RelationEntry(BaseModel, frozen=True, extra="forbid"):
    name: str
    from_: Sequence[str] = SchemaField(default=(), alias="from")
    to: Sequence[str] = ()
    many: bool = False
    cycles: bool = False
    shape: ShapeWord
    reverse: str


class StageEntry(BaseModel, frozen=True, extra="forbid"):
    name: str
    skills: Sequence[str] = ()
    next: Sequence[str] = ()
    sign_off: bool = False


class RuleEntry(BaseModel, frozen=True, extra="forbid"):
    message: str
    severity: SeverityWord
    when: TomlValue
    require: TomlValue


class AcrossEntry(BaseModel, frozen=True, extra="forbid"):
    via: str
    condition: TomlValue = SchemaField(alias="where")


class _RoleHolder(BaseModel, frozen=True):
    role: RoleWord


@dataclass(frozen=True, slots=True)
class _At:
    text: str

    @override
    def __str__(self) -> str:
        return self.text

    def key(self, key: str) -> _At:
        return _At(f"{self.text}.{key}" if self.text else key)

    def index(self, index: int) -> _At:
        return _At(f"{self.text}[{index}]")

    def fail(self, problem: str) -> Refused:
        return Refused(
            f"{self.text}: {problem}"
            if self.text
            else f"{_TOP_PREFIX}: {problem}"
        )


_TOP = _At("")


def _decode_at_path[T](at: _At, value: object, schema: type[T]) -> T | Refused:
    decoded = validate(value, schema)
    if isinstance(decoded, Invalid):
        return at.fail(
            decoded.reason.removeprefix(": ").strip().replace("\n", ", ")
        )
    return decoded


def _name(item: _Named) -> str:
    return item.name


def _no_name(_item: Rule) -> None:
    return None


def _duplicate(
    at: _At, key: str, name: str | None, others: Sequence[str | None]
) -> Refused | None:
    if name is not None and name in others:
        return at.key("name").fail(
            f"another {key} is also called {_debug(name)}"
        )
    return None


@dataclass(frozen=True, slots=True)
class _Reading[E: BaseModel, T]:
    schema: type[E]
    read: Callable[[_At, E], T | Refused]
    name_of: Callable[[T], str | None]


def _listed[E: BaseModel, T](
    at: _At, key: str, entries: Sequence[TomlValue], reading: _Reading[E, T]
) -> FrozenList[T] | Refused:
    here = at.key(key)
    read_all: FrozenList[T] = FrozenList()
    for index, entry in enumerate(entries):
        entry_at = here.index(index)
        decoded = _decode_at_path(entry_at, entry, reading.schema)
        if isinstance(decoded, Refused):
            return decoded
        item = reading.read(entry_at, decoded)
        if isinstance(item, Refused):
            return item
        clash = _duplicate(
            entry_at,
            key,
            reading.name_of(item),
            [reading.name_of(other) for other in read_all],
        )
        if clash is not None:
            return clash
        read_all = FrozenList([*read_all, item])
    return read_all


def _status(_at: _At, entry: StatusEntry) -> Status:
    return Status(
        entry.name,
        Role(entry.role),
        Colour(entry.colour) if entry.colour is not None else None,
    )


def _relation(_at: _At, entry: RelationEntry) -> Relation:
    return Relation(
        entry.name,
        FrozenList(entry.from_),
        FrozenList(entry.to),
        entry.many,
        entry.cycles,
        Shape(entry.shape),
        entry.reverse,
    )


def _stage(_at: _At, entry: StageEntry) -> Stage:
    return Stage(
        entry.name,
        FrozenList(entry.skills),
        FrozenList(entry.next),
        entry.sign_off,
    )


_STATUSES = _Reading(StatusEntry, _status, _name)

_RELATIONS = _Reading(RelationEntry, _relation, _name)

_STAGES = _Reading(StageEntry, _stage, _name)


def _board(
    at: _At, whole: _At, entries: Sequence[TomlValue]
) -> FrozenList[Status] | Refused:
    statuses = _listed(at, "status", entries, _STATUSES)
    if isinstance(statuses, Refused):
        return statuses
    missing = next(
        (
            role
            for role in Role
            if all(status.role != role for status in statuses)
        ),
        None,
    )
    if missing is not None:
        return whole.fail(f"no status has the role {_debug(missing.word())}")
    return statuses


def project_board(
    statuses: Sequence[TomlValue],
) -> FrozenList[Status] | Refused:
    return _board(_TOP, _TOP.key("status"), statuses)


def _clock(value: time) -> str:
    whole = value.replace(microsecond=0, tzinfo=None).isoformat()
    fraction = f"{value.microsecond:06d}".rstrip("0")
    return f"{whole}.{fraction}" if fraction else whole


def _offset(moment: datetime) -> str:
    offset = moment.utcoffset()
    if offset is None:
        return ""
    minutes = offset // timedelta(minutes=1)
    if minutes == 0:
        return "Z"
    hours, rest = divmod(abs(minutes), 60)
    return f"{'+' if minutes > 0 else '-'}{hours:02d}:{rest:02d}"


def _toml_time(value: datetime | date | time) -> str:
    match value:
        case datetime():
            return f"{value.date().isoformat()}T{_clock(value.timetz())}{_offset(value)}"
        case date():
            return value.isoformat()
        case time():
            return _clock(value)


def _default(at: _At, given: TomlValue | None) -> Datum | Refused | None:
    match given:
        case None:
            return None
        case bool():
            return Bool(given)
        case str():
            return Text(given)
        case datetime() | date() | time():
            return Text(_toml_time(given))
        case [*items]:
            texts = FrozenList(item for item in items if isinstance(item, str))
            return (
                Texts(texts) if len(texts) == len(items) else _bad_default(at)
            )
        case _:
            return _bad_default(at)


def _bad_default(at: _At) -> Refused:
    return at.fail(
        "default: invalid type, expected text, a list of text, true or false, or a time"
    )


def _type_word(value: FieldType) -> str:
    match value:
        case FieldTypeEnum():
            return "enum"
        case FieldTypeText():
            return "text"
        case FieldTypeTexts():
            return "texts"
        case FieldTypeTime():
            return "time"
        case FieldTypeBool():
            return "bool"


def _mismatch(value: FieldType) -> Refused:
    match value:
        case FieldTypeEnum(words):
            return Refused(f"is not one of {', '.join(words)}")
        case FieldTypeText():
            return Refused("is not text")
        case FieldTypeTime():
            return Refused("is not a time")
        case FieldTypeTexts():
            return Refused("is not a list of text")
        case FieldTypeBool():
            return Refused("is not true or false")


def admitted(value: FieldType, datum: Datum) -> Refused | None:
    match (value, datum):
        case (FieldTypeEnum(words), Text(word)) if word not in words:
            return Refused(f"{_debug(word)} is not one of {', '.join(words)}")
        case (
            (FieldTypeEnum() | FieldTypeText() | FieldTypeTime(), Text())
            | (FieldTypeTexts(), Texts())
            | (FieldTypeBool(), Bool())
        ):
            return None
        case _:
            return _mismatch(value)


def _field_type(at: _At, entry: FieldEntry) -> FieldType | Refused:
    match entry.of:
        case "enum" if not entry.values:
            return at.key("values").fail("an enum needs at least one value")
        case "enum":
            return FieldTypeEnum(FrozenList(entry.values))
        case "text":
            return FieldTypeText()
        case "texts":
            return FieldTypeTexts()
        case "time":
            return FieldTypeTime()
        case "bool":
            return FieldTypeBool()


def _role_problem(
    at: _At, value: FieldType, role: FieldRole | None
) -> Refused | None:
    if role is not None and value != role.takes():
        return at.key("role").fail(
            f"a field with the role {_debug(role.word())} has type {_type_word(role.takes())}"
        )
    return None


def _field(at: _At, entry: FieldEntry) -> Field | Refused:
    default = _default(at, entry.default)
    if isinstance(default, Refused):
        return default
    value = _field_type(at, entry)
    if isinstance(value, Refused):
        return value
    problem = admitted(value, default) if default is not None else None
    if problem is not None:
        return at.key("default").fail(problem.reason)
    role = FieldRole(entry.role) if entry.role is not None else None
    role_problem = _role_problem(at, value, role)
    if role_problem is not None:
        return role_problem
    return Field(entry.name, value, default, role)


_FIELDS = _Reading(FieldEntry, _field, _name)


def _kind(at: _At, entry: KindEntry) -> Kind | Refused:
    fields = _listed(at, "fields", entry.fields, _FIELDS)
    if isinstance(fields, Refused):
        return fields
    return Kind(
        entry.name,
        entry.label if entry.label is not None else entry.name,
        entry.icon,
        entry.colour,
        FrozenList(entry.sections),
        fields,
        FrozenList(entry.order),
    )


_KINDS = _Reading(KindEntry, _kind, _name)


def _kinds_exist(flow: Flow, at: _At, kinds: Sequence[str]) -> Refused | None:
    return next(
        (
            at.index(index).fail(f"no kind is called {_debug(name)}")
            for index, name in enumerate(kinds)
            if flow.kind(name) is None
        ),
        None,
    )


def _reverse_taken(
    relations: Sequence[Relation], index: int, relation: Relation
) -> bool:
    return any(
        other.name == relation.reverse
        or other.reverse == relation.name
        or (place != index and other.reverse == relation.reverse)
        for place, other in enumerate(relations)
    )


def _relation_problem(
    flow: Flow, index: int, relation: Relation
) -> Refused | None:
    at = _TOP.key("relation").index(index)
    from_problem = _kinds_exist(flow, at.key("from"), relation.from_)
    if from_problem is not None:
        return from_problem
    to_problem = _kinds_exist(flow, at.key("to"), relation.to)
    if to_problem is not None:
        return to_problem
    if _reverse_taken(flow.relations, index, relation):
        return at.key("reverse").fail(
            f"{_debug(relation.reverse)} is already a relation's name or reverse"
        )
    return None


def _relations_problem(flow: Flow) -> Refused | None:
    return next(
        (
            problem
            for index, relation in enumerate(flow.relations)
            if (problem := _relation_problem(flow, index, relation)) is not None
        ),
        None,
    )


type RoleHolders = FrozenOrderedDict[FieldRole, _At]


def _role_once(
    seen: RoleHolders, at: _At, field: Field
) -> RoleHolders | Refused:
    if field.role is None:
        return seen
    first = seen.get(field.role)
    if first is not None:
        return at.key("role").fail(
            f"{first} also has the role {_debug(field.role.word())}"
        )
    return FrozenOrderedDict([*seen.items(), (field.role, at)])


def _roles_seen(
    seen: RoleHolders, places: Sequence[tuple[_At, Field]]
) -> RoleHolders | Refused:
    held = seen
    for at, field in places:
        step = _role_once(held, at, field)
        if isinstance(step, Refused):
            return step
        held = step
    return held


def _shown(flow: Flow, kind: Kind, name: str) -> bool:
    return (
        name in {"status", _STAGE_KEY}
        or flow.field(kind.name, name) is not None
        or any(
            relation.name == name and relation.starts_from(kind.name)
            for relation in flow.relations
        )
    )


def _order_problem(flow: Flow, at: _At, kind: Kind) -> Refused | None:
    return next(
        (
            at
            .key("order")
            .index(place)
            .fail(
                f"{_debug(name)} is not a field or relation of {_debug(kind.name)}"
            )
            for place, name in enumerate(kind.order)
            if not _shown(flow, kind, name)
        ),
        None,
    )


def _kind_step(
    flow: Flow, seen: RoleHolders, index: int, kind: Kind
) -> RoleHolders | Refused:
    at = _TOP.key("kind").index(index)
    held = _roles_seen(
        seen,
        [
            (at.key("fields").index(place), field)
            for place, field in enumerate(kind.fields)
        ],
    )
    if isinstance(held, Refused):
        return held
    problem = _order_problem(flow, at, kind)
    return problem if problem is not None else held


def _kinds_step(flow: Flow, seen: RoleHolders) -> Refused | None:
    held = seen
    for index, kind in enumerate(flow.kinds):
        step = _kind_step(flow, held, index, kind)
        if isinstance(step, Refused):
            return step
        held = step
    return None


def _next_problem(flow: Flow, index: int, stage: Stage) -> Refused | None:
    at = _TOP.key(_STAGE_KEY).index(index).key("next")
    return next(
        (
            at.index(place).fail(f"no stage is called {_debug(following)}")
            for place, following in enumerate(stage.next)
            if flow.stage(following) is None
        ),
        None,
    )


def _stages_problem(flow: Flow) -> Refused | None:
    return next(
        (
            problem
            for index, stage in enumerate(flow.stages)
            if (problem := _next_problem(flow, index, stage)) is not None
        ),
        None,
    )


def _declarations(flow: Flow) -> Refused | None:
    if flow.kind(flow.default_kind) is None:
        return _TOP.key("default_kind").fail(
            f"no kind is called {_debug(flow.default_kind)}"
        )
    relations = _relations_problem(flow)
    if relations is not None:
        return relations
    seen = _roles_seen(
        FrozenOrderedDict(),
        [
            (_TOP.key("field").index(index), field)
            for index, field in enumerate(flow.fields)
        ],
    )
    if isinstance(seen, Refused):
        return seen
    kinds = _kinds_step(flow, seen)
    return kinds if kinds is not None else _stages_problem(flow)


def _weighs_a_move(predicate: Predicate) -> bool:
    match predicate:
        case PredicateFrom() | PredicateTo():
            return True
        case PredicateNot(inner):
            return _weighs_a_move(inner)
        case PredicateAcross(condition=condition):
            return _weighs_a_move(condition)
        case PredicateAll(parts) | PredicateAny(parts):
            return any(_weighs_a_move(part) for part in parts)
        case _:
            return False


def _word_of(at: _At, value: TomlValue) -> str | Refused:
    match value:
        case str():
            return value
        case _:
            return at.fail("is not text")


def _declared(
    at: _At, value: TomlValue, what: str, exists: Callable[[str], bool]
) -> str | Refused:
    name = _word_of(at, value)
    if isinstance(name, Refused) or exists(name):
        return name
    return at.fail(f"no {what} is called {_debug(name)}")


def _some_field(flow: Flow, name: str) -> Field | None:
    return next(
        (
            field
            for kind in flow.kinds
            if (field := flow.field(kind.name, name)) is not None
        ),
        None,
    )


def _has_target(flow: Flow, name: str) -> bool:
    return (
        name == _STAGE_KEY
        or _some_field(flow, name) is not None
        or any(relation.name == name for relation in flow.relations)
    )


def _literal(
    at: _At, field_type: FieldType, literal: TomlValue
) -> FieldLiteral | Refused:
    match (field_type, literal):
        case (FieldTypeBool(), bool()):
            return LiteralBool(literal)
        case (FieldTypeEnum(words), str()) if literal not in words:
            return at.fail(f"{_debug(literal)} is not one of its values")
        case (FieldTypeBool(), _):
            return at.fail("is not true or false")
        case (_, str()):
            return LiteralText(literal)
        case (FieldTypeTime(), datetime() | date() | time()):
            return LiteralText(_toml_time(literal))
        case _:
            return at.fail("is not text")


def _field_literal(
    flow: Flow, at: _At, name: str, literal: TomlValue
) -> PredicateField | Refused:
    here = at.key(name)
    field = _some_field(flow, name)
    if field is None:
        return here.fail("no field is called that")
    value = _literal(here, field.value, literal)
    return value if isinstance(value, Refused) else PredicateField(name, value)


def _field_atom(
    flow: Flow, at: _At, value: TomlValue
) -> PredicateField | Refused:
    match value:
        case Mapping():
            pass
        case _:
            return at.fail(
                "is not a field and its value, as { <field> = <value> }"
            )
    match [*value.items()]:
        case [(name, literal)]:
            return _field_literal(flow, at, name, literal)
        case _:
            return at.fail("names exactly one field")


def _wrapped[T](result: str | Refused, make: Callable[[str], T]) -> T | Refused:
    return result if isinstance(result, Refused) else make(result)


def _status_role(at: _At, inner: TomlValue) -> PredicateStatusRole | Refused:
    holder = validate({"role": inner}, _RoleHolder)
    if isinstance(holder, Invalid):
        return at.fail(holder.reason.removeprefix("role: "))
    return PredicateStatusRole(Role(holder.role))


_NOT_AN_ATOM = "is not an atom (kind, stage, status_role, field, has, has_section, from, to), a connective (all, any, not) or a quantifier (any, all, none)"

_MOVE_REFUSED = "a rule's require weighs a move only where its when does"

_ACROSS_REFUSED = (
    "takes a list of predicates, or { via = <relation>, where = <predicate> }"
)


@dataclass(frozen=True, slots=True)
class _Reader:
    flow: Flow
    allows_move_predicates: bool

    def read(self, at: _At, value: TomlValue) -> Predicate | Refused:
        match value:
            case Mapping():
                pass
            case _:
                return at.fail("is not a predicate, an inline table of one key")
        match [*value.items()]:
            case [(key, inner)]:
                return self._atom(at.key(key), key, inner)
            case _:
                return at.fail("a predicate has exactly one key")

    def _atom(
        self, here: _At, key: str, inner: TomlValue
    ) -> Predicate | Refused:
        match key:
            case "kind" | "stage" | "has":
                return self._named(here, key, inner)
            case "status_role":
                return _status_role(here, inner)
            case "has_section":
                return _wrapped(_word_of(here, inner), PredicateHasSection)
            case "field":
                return _field_atom(self.flow, here, inner)
            case _:
                return self._connective(here, key, inner)

    def _named(
        self, here: _At, key: str, inner: TomlValue
    ) -> Predicate | Refused:
        flow = self.flow
        match key:
            case "kind":
                return _wrapped(
                    _declared(
                        here,
                        inner,
                        "kind",
                        lambda name: flow.kind(name) is not None,
                    ),
                    PredicateKind,
                )
            case "stage":
                return _wrapped(
                    _declared(
                        here,
                        inner,
                        "stage",
                        lambda name: flow.stage(name) is not None,
                    ),
                    PredicateStage,
                )
            case _:
                return _wrapped(
                    _declared(
                        here,
                        inner,
                        "field or relation",
                        lambda name: _has_target(flow, name),
                    ),
                    PredicateHas,
                )

    def _connective(
        self, here: _At, key: str, inner: TomlValue
    ) -> Predicate | Refused:
        match key:
            case "from" | "to" if not self.allows_move_predicates:
                return here.fail(_MOVE_REFUSED)
            case "from":
                return self._nested(here, inner, PredicateFrom)
            case "to":
                return self._nested(here, inner, PredicateTo)
            case "not":
                return self._nested(here, inner, PredicateNot)
            case "all" | "any" | "none":
                return self._combined(here, key, inner)
            case _:
                return here.fail(_NOT_AN_ATOM)

    def _nested(
        self,
        here: _At,
        inner: TomlValue,
        make: Callable[[Predicate], Predicate],
    ) -> Predicate | Refused:
        read = self.read(here, inner)
        return read if isinstance(read, Refused) else make(read)

    def _each(
        self, at: _At, items: Sequence[TomlValue]
    ) -> FrozenList[Predicate] | Refused:
        read = FrozenList(
            self.read(at.index(index), item) for index, item in enumerate(items)
        )
        refused = next(
            (part for part in read if isinstance(part, Refused)), None
        )
        return (
            refused
            if refused is not None
            else FrozenList(
                part for part in read if not isinstance(part, Refused)
            )
        )

    def _across(
        self, at: _At, key: str, value: TomlValue
    ) -> PredicateAcross | Refused:
        across = _decode_at_path(at, value, AcrossEntry)
        if isinstance(across, Refused):
            return across
        if self.flow.relation(across.via) is None:
            return at.key("via").fail(
                f"no relation or reverse is called {_debug(across.via)}"
            )
        condition = self.read(at.key("where"), across.condition)
        if isinstance(condition, Refused):
            return condition
        return PredicateAcross(Quantifier(key.title()), across.via, condition)

    def _combined(
        self, at: _At, key: str, value: TomlValue
    ) -> Predicate | Refused:
        match value:
            case [*items] if key != "none":
                each = self._each(at, items)
                if isinstance(each, Refused):
                    return each
                return (
                    PredicateAll(each) if key == "all" else PredicateAny(each)
                )
            case Mapping():
                return self._across(at, key, value)
            case _ if key == "none":
                return at.fail(
                    "takes { via = <relation>, where = <predicate> }"
                )
            case _:
                return at.fail(_ACROSS_REFUSED)


def _rule(flow: Flow, at: _At, entry: RuleEntry) -> Rule | Refused:
    when = _Reader(flow, allows_move_predicates=True).read(
        at.key("when"), entry.when
    )
    if isinstance(when, Refused):
        return when
    weighs = _weighs_a_move(when)
    require = _Reader(flow, allows_move_predicates=weighs).read(
        at.key("require"), entry.require
    )
    if isinstance(require, Refused):
        return require
    return Rule(entry.message, Severity(entry.severity), when, require)


def _rules(
    flow: Flow, entries: Sequence[TomlValue]
) -> FrozenList[Rule] | Refused:
    reading = _Reading(
        RuleEntry, lambda at, entry: _rule(flow, at, entry), _no_name
    )
    return _listed(_TOP, "rule", entries, reading)


def _declared_flow(file: File) -> Flow | Refused:
    default_board = _board(_TOP, _TOP, file.status)
    if isinstance(default_board, Refused):
        return default_board
    fields = _listed(_TOP, "field", file.field, _FIELDS)
    if isinstance(fields, Refused):
        return fields
    kinds = _listed(_TOP, "kind", file.kind, _KINDS)
    if isinstance(kinds, Refused):
        return kinds
    relations = _listed(_TOP, "relation", file.relation, _RELATIONS)
    if isinstance(relations, Refused):
        return relations
    stages = _listed(_TOP, "stage", file.stage, _STAGES)
    if isinstance(stages, Refused):
        return stages
    return Flow(
        file.default_kind,
        default_board,
        FrozenList(),
        fields,
        kinds,
        relations,
        stages,
        FrozenList(),
    )


def _assembled(file: File) -> Flow | Refused:
    flow = _declared_flow(file)
    if isinstance(flow, Refused):
        return flow
    problem = _declarations(flow)
    if problem is not None:
        return problem
    rules = _rules(flow, file.rule)
    return rules if isinstance(rules, Refused) else replace(flow, rules=rules)


def decoded(table: Table) -> Flow | Refused:
    file = _decode_at_path(_TOP, table, File)
    return file if isinstance(file, Refused) else _assembled(file)


def load(text: str) -> Flow | Refused:
    file = decode_toml(text, File)
    if isinstance(file, Invalid):
        return Refused(f"{_TOP_PREFIX}: {file.reason}")
    return _assembled(file)
