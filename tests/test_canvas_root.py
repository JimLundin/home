from ordered import FrozenList
from pydantic import BaseModel, Field

from home.core.canvas.code import CodeRef
from home.core.canvas.options import Choice, Options, PastLast
from home.core.canvas.progress import CountBar, Counted, OverTotal, Progress
from home.core.canvas.root import (
    BadName,
    Canvas,
    CanvasEntry,
    CanvasFile,
    CanvasKey,
    CanvasName,
    CodeBlock,
    Json,
    OptionsBlock,
    ProgressBlock,
    ProseBlock,
    ProseText,
    block_checked,
    canvas_encode,
    canvas_entry_of,
    canvas_file_encode,
    canvas_file_parse,
    canvas_markdown,
    canvas_name,
    canvas_new,
    canvas_parse,
    canvas_schema,
    issue_key,
)
from home.core.canvas.rules import (
    LongLabel,
    Twice,
    distinct,
    line,
    quoted,
    short,
)
from home.core.canvas.statechart import UnknownTo
from home.core.clock import UnixMillis
from home.core.ids import ProjectId
from home.core.issue_ids import IssueId, IssueKey
lazy from home.core.canvas.wire import Listed

PROSE = ProseBlock(
    prose=ProseText(text="The core decides; the store **keeps**.")
)

TWO_CHOICES = FrozenList((
    Choice(label="Here", gets="sync", costs="size"),
    Choice(label="There", gets="room", costs="a server"),
))


def _canvas() -> Canvas:
    built = canvas_new("Why a store", (PROSE,))
    assert isinstance(built, Canvas)
    return built


def _file() -> CanvasFile:
    return CanvasFile(
        written=UnixMillis(1_795_000_000_000),
        by="devbox·claude",
        canvas=_canvas(),
    )


def test_a_canvas_name_is_lowercase_words_joined_by_dashes() -> None:
    for name in ["design", "design-tree", "step-2"]:
        assert str(canvas_name(name)) == name


def test_a_name_that_isnt_lowercase_words_joined_by_dashes_is_refused_saying_how_to_name_it() -> (
    None
):
    for name in [
        "Design Tree",
        "",
        "design--tree",
        "-design",
        "design-",
        "a/b",
        "../x",
        "design_tree",
    ]:
        refused = canvas_name(name)
        assert refused == BadName(name)
        assert (
            str(refused)
            == f"`{name}` isn't a canvas name: name it with lowercase words joined by `-`, such as `design-tree`"
        )


def test_a_canvas_file_reads_back_as_it_was_written() -> None:
    assert canvas_file_parse(canvas_file_encode(_file())) == _file()


def test_a_canvas_file_is_written_pretty_with_a_closing_newline() -> None:
    assert (
        canvas_file_encode(_file())
        == '{\n  "written": 1795000000000,\n  "by": "devbox·claude",\n  "canvas": {\n    "title": "Why a store",\n    "blocks": [\n      {\n        "prose": {\n          "text": "The core decides; the store **keeps**."\n        }\n      }\n    ]\n  }\n}\n'
    )


def test_a_canvas_is_read_from_its_json_with_each_block_named_by_its_kind() -> (
    None
):
    text = '{"title": "Why a store", "blocks": [{"prose": {"text": "The core decides; the store **keeps**."}}]}'
    assert canvas_parse(text) == _canvas()


def test_a_canvas_reads_back_from_its_encoding() -> None:
    built = canvas_new(
        "t",
        (
            PROSE,
            CodeBlock(code=CodeRef(path="a.py", lines=(3, 4), commit="abc")),
            ProgressBlock(
                progress=Progress(
                    label="Done", bar=CountBar(count=Counted(done=1, total=2))
                )
            ),
            OptionsBlock(
                options=Options(
                    question="Where?", options=TWO_CHOICES, pick=1, why="room"
                )
            ),
        ),
    )
    assert isinstance(built, Canvas)
    assert canvas_parse(canvas_encode(built)) == built


def test_json_that_isnt_a_canvas_or_a_canvas_file_is_refused_as_not_a_canvas() -> (
    None
):
    refused = [
        canvas_parse('{"blocks": []}'),
        canvas_file_parse('{"canvas": {"title": "t", "blocks": []}}'),
        canvas_parse("not json"),
        canvas_parse('{"title": "t", "blocks": [], "extra": 1}'),
        canvas_file_parse(
            '{"written": -1, "by": "b", "canvas": {"title": "t", "blocks": []}}'
        ),
    ]
    for found in refused:
        assert isinstance(found, Json)
        assert str(found).startswith("not a canvas: ")


def test_a_block_is_named_by_exactly_one_kind() -> None:
    both = '{"title": "t", "blocks": [{"prose": {"text": "a"}, "code": {"path": "p"}}]}'
    assert isinstance(canvas_parse(both), Json)


def test_a_canvas_file_whose_progress_breaks_a_drawing_rule_is_refused_as_a_canvas_is() -> (
    None
):
    canvas = '{"title": "t", "blocks": [{"progress": {"label": "Build", "bar": {"count": {"done": 3, "total": 2}}}}]}'
    file = f'{{"written": 5, "by": "devbox·claude", "canvas": {canvas}}}'
    refused = OverTotal("Build", 3, 2)
    assert canvas_file_parse(file) == refused
    assert canvas_parse(canvas) == refused


def test_a_canvas_file_whose_canvas_breaks_a_drawing_rule_is_refused_as_a_canvas_is() -> (
    None
):
    canvas = '{"title": "t", "blocks": [{"statechart": {"states": [{"id": "open", "label": "Open"}], "start": "open", "transitions": [{"from": "open", "to": "gone", "event": "go"}], "path": []}}]}'
    file = f'{{"written": 5, "by": "devbox·claude", "canvas": {canvas}}}'
    refused = UnknownTo("gone")
    assert canvas_file_parse(file) == refused
    assert canvas_parse(canvas) == refused


CROWDED = '{"title": "t", "blocks": [{"diagram": {"nodes": [{"id": "a", "label": "A", "step": 1}, {"id": "a", "label": "B", "step": 1}], "edges": [], "groups": []}}]}'


def test_decoding_a_canvas_or_a_canvas_file_that_breaks_a_drawing_rule_refuses_it_by_any_path() -> (
    None
):
    said = "two nodes are called `a`: give each node its own id"
    file = f'{{"written": 5, "by": "devbox·claude", "canvas": {CROWDED}}}'
    assert canvas_parse(CROWDED) == Twice("node", "a")
    assert canvas_file_parse(file) == Twice("node", "a")
    assert str(canvas_file_parse(file)) == said


def test_a_canvas_built_with_a_block_that_breaks_a_drawing_rule_is_refused_as_decoding_it_is() -> (
    None
):
    built = canvas_new(
        "t",
        (
            OptionsBlock(
                options=Options(
                    question="Where?",
                    options=TWO_CHOICES,
                    pick=3,
                    why="it syncs",
                )
            ),
        ),
    )
    assert built == PastLast(pick=3, last=1)


def test_the_first_block_that_breaks_a_drawing_rule_is_the_one_refused() -> (
    None
):
    over = ProgressBlock(
        progress=Progress(
            label="Build", bar=CountBar(count=Counted(done=3, total=2))
        )
    )
    assert canvas_new("t", (PROSE, over)) == OverTotal("Build", 3, 2)
    assert block_checked(over) == OverTotal("Build", 3, 2)
    assert block_checked(PROSE) == PROSE


def test_a_canvas_is_marked_down_as_a_title_then_each_block() -> None:
    built = canvas_new(
        "  Why a store ",
        (
            ProseBlock(prose=ProseText(text="  Body  ")),
            CodeBlock(code=CodeRef(path="a.py")),
        ),
    )
    assert isinstance(built, Canvas)
    assert canvas_markdown(built) == "# Why a store\n\nBody\n\n[a.py](a.py)\n"


def test_the_schema_is_json_that_names_the_canvas_fields() -> None:
    schema = canvas_schema()
    assert schema.endswith("}\n")
    assert '"title"' in schema
    assert '"blocks"' in schema
    assert '"additionalProperties": false' in schema


def test_a_canvas_entry_takes_its_stamp_from_the_file() -> None:
    name = CanvasName("design")
    assert canvas_entry_of(name, _file()) == CanvasEntry(
        name, UnixMillis(1_795_000_000_000), "devbox·claude"
    )


def test_canvas_keys_order_by_project_then_issue_then_name() -> None:
    first = CanvasKey(ProjectId("a00000"), IssueId("2"), CanvasName("b"))
    second = CanvasKey(ProjectId("a00000"), IssueId("2"), CanvasName("c"))
    third = CanvasKey(ProjectId("b00000"), IssueId("1"), CanvasName("a"))
    assert sorted([third, second, first]) == [first, second, third]


def test_a_repeated_id_is_named_with_its_part() -> None:
    assert distinct("node", ("a", "b", "a")) == Twice("node", "a")
    assert (
        str(Twice("node", "a"))
        == "two nodes are called `a`: give each node its own id"
    )


def test_distinct_ids_pass() -> None:
    assert distinct("node", ("a", "b")) is None
    assert distinct("node", ()) is None


def test_a_label_over_eight_words_is_refused_trimmed() -> None:
    long = " one two three four five six seven eight nine "
    assert short(("fine", long)) == LongLabel(
        "one two three four five six seven eight nine"
    )
    assert (
        str(LongLabel("x"))
        == "the label `x` is over 8 words: put the detail in prose"
    )


def test_a_label_of_eight_words_passes() -> None:
    assert short(("one two three four five six seven eight",)) is None


def test_a_line_collapses_every_run_of_whitespace() -> None:
    assert line("  a \n\t b  ") == "a b"


def test_a_quoted_label_is_one_line_with_quotes_escaped() -> None:
    assert quoted('say "hi"\n there') == '"say #quot;hi#quot; there"'


def test_a_json_refusal_says_the_input_is_not_a_canvas() -> None:
    assert str(Json("why")) == "not a canvas: why"


def test_a_canvas_of_every_block_kind_reads_back_and_is_marked_down() -> None:
    text = '{"title": "t", "blocks": [{"diagram": {"nodes": [{"id": "a", "label": "A", "step": 1}], "edges": [{"from": "a", "to": "a", "step": 1}]}}, {"statechart": {"states": [{"id": "s", "label": "S"}], "start": "s", "transitions": []}}, {"changes": {"groups": [{"kind": "core", "entries": [{"code": {"path": "a.py"}, "note": "n", "tag": "perf"}]}]}}]}'
    built = canvas_parse(text)
    assert isinstance(built, Canvas)
    assert canvas_parse(canvas_encode(built)) == built
    assert canvas_markdown(built) == (
        '# t\n\n```mermaid\nflowchart LR\n    n0["A"]\n    n0 --> n0\n```\n\n'
        '```mermaid\nstateDiagram-v2\n    state "S" as s0\n    [*] --> s0\n```\n\n'
        "**Core**\n\n- [a.py](a.py): n (perf)\n"
    )


def _diagram_with(node_step: int, edge_source: str) -> str:
    return f'{{"title": "t", "blocks": [{{"diagram": {{"nodes": [{{"id": "a", "label": "A", "step": {node_step}}}], "edges": [{{"{edge_source}": "a", "to": "a", "step": 1}}]}}}}]}}'


def test_an_edge_keyed_from_underscore_is_refused_as_an_unknown_field() -> None:
    assert isinstance(canvas_parse(_diagram_with(1, "from_")), Json)
    assert isinstance(canvas_parse(_diagram_with(1, "from")), Canvas)


def test_a_transition_keyed_from_underscore_is_refused_as_an_unknown_field() -> (
    None
):
    text = '{"title": "t", "blocks": [{"statechart": {"states": [{"id": "s", "label": "S"}], "start": "s", "transitions": [{"from_": "s", "to": "s", "event": "e"}], "path": []}}]}'
    assert isinstance(canvas_parse(text), Json)


def test_a_step_zero_is_refused_with_one_reason() -> None:
    refused = canvas_parse(_diagram_with(0, "from"))
    assert isinstance(refused, Json)
    assert (
        refused.reason
        == "blocks.0.diagram.diagram.nodes.0.step: a diagram has a step 0: number its steps from 1"
    )


def test_a_pick_past_the_largest_count_is_refused_as_json() -> None:
    text = f'{{"title": "t", "blocks": [{{"options": {{"question": "q", "options": [], "pick": {2**64}, "why": "w"}}}}]}}'
    assert isinstance(canvas_parse(text), Json)


def test_a_control_character_is_not_whitespace() -> None:
    assert line("a\x1fb  c") == "a\x1fb c"
    assert short(("a\x1fb c d e f g h i",)) is None
    prose = ProseBlock(prose=ProseText(text="\x1f hi \x1f"))
    assert canvas_markdown(
        Canvas(title="t", blocks=FrozenList((prose,)))
    ).endswith("\x1f hi \x1f\n")


class _Variant(BaseModel):
    required: Listed[str]


class _BlockDef(BaseModel):
    one_of: Listed[_Variant] = Field(alias="oneOf")


class _Minimum(BaseModel):
    minimum: int


class _StepProperty(BaseModel):
    step: _Minimum


class _Part(BaseModel):
    properties: _StepProperty


class _Defs(BaseModel):
    Block: _BlockDef
    Node: _Part
    Edge: _Part


class _Schema(BaseModel):
    defs: _Defs = Field(alias="$defs")
    required: Listed[str]


def test_the_schema_defines_each_block_kind_as_one_of_its_variants() -> None:
    schema = _Schema.model_validate_json(canvas_schema())
    kinds = sorted(
        next(iter(variant.required)) for variant in schema.defs.Block.one_of
    )
    assert kinds == [
        "changes",
        "code",
        "diagram",
        "options",
        "progress",
        "prose",
        "statechart",
    ]
    assert list(schema.required) == ["title", "blocks"]


def test_the_schema_gives_a_diagram_step_a_minimum_of_1() -> None:
    schema = _Schema.model_validate_json(canvas_schema())
    assert schema.defs.Node.properties.step.minimum == 1
    assert schema.defs.Edge.properties.step.minimum == 1


def test_a_canvas_key_names_its_issue() -> None:
    key = CanvasKey(ProjectId("000001"), IssueId("7"), CanvasName("design"))
    assert issue_key(key) == IssueKey(ProjectId("000001"), IssueId("7"))
