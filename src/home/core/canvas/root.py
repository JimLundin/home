from dataclasses import dataclass
from typing import Annotated, override
lazy from collections.abc import Sequence

from ordered import FrozenList
from pydantic import BaseModel, Discriminator, Tag, ValidationError
from pydantic_core import to_json

from home.core.canvas.changes import Changes, ChangesError
from home.core.canvas.diagram import Diagram, DiagramError
from home.core.canvas.options import Options, OptionsError
from home.core.canvas.progress import Progress, ProgressError
from home.core.canvas.rules import LongLabel, Twice, trimmed
from home.core.canvas.schema import schemars_like
from home.core.canvas.statechart import Statechart, StatechartError
from home.core.canvas.wire import Listed, lone_key
from home.core.issue_ids import IssueKey
lazy from home.core.canvas.code import CodeRef
lazy from home.core.clock import UnixMillis
lazy from home.core.ids import ProjectId
lazy from home.core.issue_ids import IssueId

NAME_CHARACTERS = "abcdefghijklmnopqrstuvwxyz0123456789"


@dataclass(frozen=True, slots=True)
class Json:
    reason: str

    @override
    def __str__(self) -> str:
        return f"not a canvas: {self.reason}"


type CanvasError = (
    Json
    | LongLabel
    | Twice
    | DiagramError
    | StatechartError
    | ProgressError
    | OptionsError
    | ChangesError
)


class ProseText(BaseModel, frozen=True, extra="forbid"):
    text: str


class ProseBlock(BaseModel, frozen=True, extra="forbid"):
    prose: ProseText


class DiagramBlock(BaseModel, frozen=True, extra="forbid"):
    diagram: Diagram


class StatechartBlock(BaseModel, frozen=True, extra="forbid"):
    statechart: Statechart


class ProgressBlock(BaseModel, frozen=True, extra="forbid"):
    progress: Progress


class OptionsBlock(BaseModel, frozen=True, extra="forbid"):
    options: Options


class CodeBlock(BaseModel, frozen=True, extra="forbid"):
    code: CodeRef


class ChangesBlock(BaseModel, frozen=True, extra="forbid"):
    changes: Changes


type Block = Annotated[
    Annotated[ProseBlock, Tag("prose")]
    | Annotated[DiagramBlock, Tag("diagram")]
    | Annotated[StatechartBlock, Tag("statechart")]
    | Annotated[ProgressBlock, Tag("progress")]
    | Annotated[OptionsBlock, Tag("options")]
    | Annotated[ChangesBlock, Tag("changes")]
    | Annotated[CodeBlock, Tag("code")],
    Discriminator(lone_key),
]


class Canvas(BaseModel, frozen=True, extra="forbid"):
    title: str
    blocks: Listed[Block]


@dataclass(frozen=True, slots=True)
class CanvasFile:
    written: UnixMillis
    by: str
    canvas: Canvas


def block_markdown(block: Block) -> str:
    match block:
        case ProseBlock(prose=prose):
            text = f"{trimmed(prose.text)}\n"
        case DiagramBlock(diagram=diagram):
            text = diagram.mermaid()
        case StatechartBlock(statechart=chart):
            text = chart.mermaid()
        case ProgressBlock(progress=progress):
            text = progress.markdown()
        case OptionsBlock(options=options):
            text = options.markdown()
        case ChangesBlock(changes=changes):
            text = changes.markdown()
        case CodeBlock(code=code):
            text = f"{code.link()}\n"
    return text


def block_checked(block: Block) -> Block | CanvasError:
    match block:
        case ProseBlock() | CodeBlock():
            return block
        case DiagramBlock(diagram=diagram):
            return diagram.check() or block
        case StatechartBlock(statechart=chart):
            return chart.check() or block
        case ProgressBlock(progress=progress):
            return progress.check() or block
        case OptionsBlock(options=options):
            return options.check() or block
        case ChangesBlock(changes=changes):
            return changes.check() or block


def _all_checked(blocks: Sequence[Block]) -> FrozenList[Block] | CanvasError:
    checked: list[Block] = []
    for block in blocks:
        found = block_checked(block)
        match found:
            case BaseModel():
                checked.append(found)
            case _:
                return found
    return FrozenList(checked)


def canvas_new(title: str, blocks: Sequence[Block]) -> Canvas | CanvasError:
    checked = _all_checked(blocks)
    match checked:
        case FrozenList():
            return Canvas(title=title, blocks=checked)
        case _:
            return checked


def _reason(error: ValidationError) -> str:
    return ", ".join(
        f"{'.'.join(map(str, detail.get('loc', ())))}: {detail.get('msg', '')}"
        for detail in error.errors(
            include_context=False, include_input=False, include_url=False
        )
    )


def _decoded[T: BaseModel](text: str, schema: type[T]) -> T | Json:
    try:
        return schema.model_validate_json(
            text, strict=True, by_alias=True, by_name=False
        )
    except ValidationError as error:
        return Json(_reason(error))


def canvas_parse(text: str) -> Canvas | CanvasError:
    drawn = _decoded(text, Canvas)
    match drawn:
        case Canvas():
            return canvas_new(drawn.title, drawn.blocks)
        case _:
            return drawn


def canvas_schema() -> str:
    return (
        to_json(schemars_like(Canvas.model_json_schema()), indent=2).decode()
        + "\n"
    )


def canvas_encode(canvas: Canvas) -> str:
    return canvas.model_dump_json(indent=2)


def canvas_markdown(canvas: Canvas) -> str:
    return "\n".join([
        f"# {trimmed(canvas.title)}\n",
        *(block_markdown(block) for block in canvas.blocks),
    ])


@dataclass(frozen=True, order=True, slots=True)
class CanvasName:
    text: str

    @override
    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True, slots=True)
class BadName:
    name: str

    @override
    def __str__(self) -> str:
        return f"`{self.name}` isn't a canvas name: name it with lowercase words joined by `-`, such as `design-tree`"


def canvas_name(text: str) -> CanvasName | BadName:
    if all(
        word and all(character in NAME_CHARACTERS for character in word)
        for word in text.split("-")
    ):
        return CanvasName(text)
    return BadName(text)


@dataclass(frozen=True, order=True, slots=True)
class CanvasKey:
    project: ProjectId
    issue: IssueId
    name: CanvasName


def issue_key(key: CanvasKey) -> IssueKey:
    return IssueKey(key.project, key.issue)
