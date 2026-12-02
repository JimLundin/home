from dataclasses import dataclass
from enum import Enum

from ordered import FrozenList

lazy from home.core.ids import ProjectId
lazy from home.core.issue.model import Datum, Issue


class Colour(Enum):
    GRAY = "gray"
    BLUE = "blue"
    GREEN = "green"
    YELLOW = "yellow"
    ORANGE = "orange"
    RED = "red"
    PINK = "pink"
    PURPLE = "purple"


class Role(Enum):
    IDLE = "idle"
    STARTABLE = "startable"
    ACTIVE = "active"
    REVIEW = "review"
    TERMINAL = "terminal"
    DROPPED = "dropped"

    def word(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Status:
    name: str
    role: Role
    colour: Colour | None


@dataclass(frozen=True, slots=True)
class Board:
    project: ProjectId
    statuses: FrozenList[Status]


@dataclass(frozen=True, slots=True)
class FieldTypeEnum:
    values: FrozenList[str]


@dataclass(frozen=True, slots=True)
class FieldTypeText:
    pass


@dataclass(frozen=True, slots=True)
class FieldTypeTexts:
    pass


@dataclass(frozen=True, slots=True)
class FieldTypeTime:
    pass


@dataclass(frozen=True, slots=True)
class FieldTypeBool:
    pass


type FieldType = (
    FieldTypeEnum
    | FieldTypeText
    | FieldTypeTexts
    | FieldTypeTime
    | FieldTypeBool
)


class FieldRole(Enum):
    LABELS = "labels"
    BRANCH = "branch"
    CREATED = "created"

    def word(self) -> str:
        return self.value

    def takes(self) -> FieldType:
        match self:
            case FieldRole.LABELS:
                return FieldTypeTexts()
            case FieldRole.BRANCH:
                return FieldTypeText()
            case FieldRole.CREATED:
                return FieldTypeTime()


@dataclass(frozen=True, slots=True)
class Field:
    name: str
    value: FieldType
    default: Datum | None
    role: FieldRole | None


@dataclass(frozen=True, slots=True)
class Kind:
    name: str
    label: str
    icon: str | None
    colour: str | None
    sections: FrozenList[str]
    fields: FrozenList[Field]
    order: FrozenList[str]


class Shape(Enum):
    HIERARCHY = "hierarchy"
    DEPENDENCY = "dependency"


def _any_or_listed(kinds: FrozenList[str], kind: str) -> bool:
    return not kinds or kind in kinds


@dataclass(frozen=True, slots=True)
class Relation:
    name: str
    from_: FrozenList[str]
    to: FrozenList[str]
    many: bool
    cycles: bool
    shape: Shape
    reverse: str

    def starts_from(self, kind: str) -> bool:
        return _any_or_listed(self.from_, kind)

    def reaches(self, kind: str) -> bool:
        return _any_or_listed(self.to, kind)


@dataclass(frozen=True, slots=True)
class Stage:
    name: str
    skills: FrozenList[str]
    next: FrozenList[str]
    sign_off: bool


class Severity(Enum):
    WARN = "warn"
    ERROR = "error"


class Quantifier(Enum):
    ANY = "Any"
    ALL = "All"
    NONE = "None"


@dataclass(frozen=True, slots=True)
class LiteralText:
    value: str


@dataclass(frozen=True, slots=True)
class LiteralBool:
    value: bool


type Literal = LiteralText | LiteralBool


@dataclass(frozen=True, slots=True)
class PredicateKind:
    name: str


@dataclass(frozen=True, slots=True)
class PredicateStage:
    name: str


@dataclass(frozen=True, slots=True)
class PredicateStatusRole:
    role: Role


@dataclass(frozen=True, slots=True)
class PredicateField:
    name: str
    value: Literal


@dataclass(frozen=True, slots=True)
class PredicateHas:
    name: str


@dataclass(frozen=True, slots=True)
class PredicateHasSection:
    heading: str


@dataclass(frozen=True, slots=True)
class PredicateFrom:
    inner: Predicate


@dataclass(frozen=True, slots=True)
class PredicateTo:
    inner: Predicate


@dataclass(frozen=True, slots=True)
class PredicateAll:
    parts: FrozenList[Predicate]


@dataclass(frozen=True, slots=True)
class PredicateAny:
    parts: FrozenList[Predicate]


@dataclass(frozen=True, slots=True)
class PredicateNot:
    inner: Predicate


@dataclass(frozen=True, slots=True)
class PredicateAcross:
    quantifier: Quantifier
    via: str
    condition: Predicate


type Predicate = (
    PredicateKind
    | PredicateStage
    | PredicateStatusRole
    | PredicateField
    | PredicateHas
    | PredicateHasSection
    | PredicateFrom
    | PredicateTo
    | PredicateAll
    | PredicateAny
    | PredicateNot
    | PredicateAcross
)


@dataclass(frozen=True, slots=True)
class Rule:
    message: str
    severity: Severity
    when: Predicate
    require: Predicate


@dataclass(frozen=True, slots=True)
class Flow:
    default_kind: str
    default_board: FrozenList[Status]
    boards: FrozenList[Board]
    fields: FrozenList[Field]
    kinds: FrozenList[Kind]
    relations: FrozenList[Relation]
    stages: FrozenList[Stage]
    rules: FrozenList[Rule]

    def kind(self, name: str) -> Kind | None:
        return next((kind for kind in self.kinds if kind.name == name), None)

    def stage(self, name: str) -> Stage | None:
        return next(
            (stage for stage in self.stages if stage.name == name), None
        )

    def board(self, project: ProjectId) -> FrozenList[Status]:
        return next(
            (
                board.statuses
                for board in self.boards
                if board.project == project
            ),
            self.default_board,
        )

    def status(self, project: ProjectId, name: str) -> Status | None:
        return next(
            (status for status in self.board(project) if status.name == name),
            None,
        )

    def role(self, issue: Issue) -> Role | None:
        status = self.status(issue.project, issue.status)
        return status.role if status is not None else None

    def holding(self, project: ProjectId, role: Role) -> str | None:
        return next(
            (
                status.name
                for status in self.board(project)
                if status.role == role
            ),
            None,
        )

    def relation(self, name: str) -> tuple[Relation, bool] | None:
        return next(
            (
                (relation, relation.name != name)
                for relation in self.relations
                if name in {relation.name, relation.reverse}
            ),
            None,
        )

    def fields_of(self, kind: str) -> FrozenList[Field]:
        declared = self.kind(kind)
        own = declared.fields if declared is not None else FrozenList()
        return FrozenList([*self.fields, *own])

    def field(self, kind: str, name: str) -> Field | None:
        return next(
            (field for field in self.fields_of(kind) if field.name == name),
            None,
        )

    def field_with(self, kind: str, role: FieldRole) -> Field | None:
        return next(
            (field for field in self.fields_of(kind) if field.role == role),
            None,
        )
