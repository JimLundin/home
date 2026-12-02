from ordered import FrozenList

from home.core.canvas.root import (
    BadName,
    Canvas,
    CanvasKey,
    CanvasName,
    Json,
    ProseBlock,
    ProseText,
    canvas_encode,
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
from home.core.ids import ProjectId
from home.core.issue_ids import IssueId, IssueKey

PROSE = ProseBlock(
    prose=ProseText(text="The core decides; the store **keeps**.")
)


def _canvas() -> Canvas:
    built = canvas_new("Why a store", (PROSE,))
    assert isinstance(built, Canvas)
    return built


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


def test_a_canvas_is_read_from_its_json_with_each_block_named_by_its_kind() -> (
    None
):
    text = '{"title": "Why a store", "blocks": [{"prose": {"text": "The core decides; the store **keeps**."}}]}'
    assert canvas_parse(text) == _canvas()


def test_a_canvas_reads_back_from_its_encoding() -> None:
    built = canvas_new("t", (PROSE,))
    assert isinstance(built, Canvas)
    assert canvas_parse(canvas_encode(built)) == built


def test_json_that_isnt_a_canvas_is_refused_as_not_a_canvas() -> None:
    refused = [
        canvas_parse('{"blocks": []}'),
        canvas_parse("not json"),
        canvas_parse('{"title": "t", "blocks": [], "extra": 1}'),
    ]
    for found in refused:
        assert isinstance(found, Json)
        assert str(found).startswith("not a canvas: ")


def test_a_block_is_named_by_exactly_one_kind() -> None:
    both = '{"title": "t", "blocks": [{"prose": {"text": "a"}, "diagram": {"nodes": [], "edges": []}}]}'
    assert isinstance(canvas_parse(both), Json)


def test_a_canvas_whose_canvas_breaks_a_drawing_rule_is_refused_as_a_canvas_is() -> (
    None
):
    canvas = '{"title": "t", "blocks": [{"statechart": {"states": [{"id": "open", "label": "Open"}], "start": "open", "transitions": [{"from": "open", "to": "gone", "event": "go"}], "path": []}}]}'
    refused = UnknownTo("gone")
    assert canvas_parse(canvas) == refused


CROWDED = '{"title": "t", "blocks": [{"diagram": {"nodes": [{"id": "a", "label": "A", "step": 1}, {"id": "a", "label": "B", "step": 1}], "edges": [], "groups": []}}]}'


def test_decoding_a_canvas_that_breaks_a_drawing_rule_refuses_it() -> None:
    said = "two nodes are called `a`: give each node its own id"
    assert canvas_parse(CROWDED) == Twice("node", "a")
    assert str(canvas_parse(CROWDED)) == said


def test_a_canvas_is_marked_down_as_a_title_then_each_block() -> None:
    built = canvas_new(
        "  Why a store ", (ProseBlock(prose=ProseText(text="  Body  ")),)
    )
    assert isinstance(built, Canvas)
    assert canvas_markdown(built) == "# Why a store\n\nBody\n"


def test_the_schema_is_json_that_names_the_canvas_fields() -> None:
    schema = canvas_schema()
    assert schema.endswith("}\n")
    assert '"title"' in schema
    assert '"blocks"' in schema
    assert '"additionalProperties": false' in schema


def test_the_schema_defines_each_block_kind_as_one_of_its_variants() -> None:
    schema = canvas_schema()
    kinds = ["ProseBlock", "DiagramBlock", "StatechartBlock"]
    refs = ",\n".join(
        f'        {{\n          "$ref": "#/$defs/{kind}"\n        }}'
        for kind in kinds
    )
    assert f'"oneOf": [\n{refs}\n      ]' in schema
    assert '"required": [\n    "title",\n    "blocks"\n  ]' in schema


def test_a_block_of_a_cut_kind_is_refused() -> None:
    text = '{"title": "t", "blocks": [{"code": {"text": "x"}}]}'
    assert isinstance(canvas_parse(text), Json)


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
    text = '{"title": "t", "blocks": [{"diagram": {"nodes": [{"id": "a", "label": "A", "step": 1}], "edges": [{"from": "a", "to": "a", "step": 1}]}}, {"statechart": {"states": [{"id": "s", "label": "S"}], "start": "s", "transitions": []}}]}'
    built = canvas_parse(text)
    assert isinstance(built, Canvas)
    assert canvas_parse(canvas_encode(built)) == built
    assert canvas_markdown(built) == (
        '# t\n\n```mermaid\nflowchart LR\n    n0["A"]\n    n0 --> n0\n```\n\n'
        '```mermaid\nstateDiagram-v2\n    state "S" as s0\n    [*] --> s0\n```\n'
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


def test_a_control_character_is_not_whitespace() -> None:
    assert line("a\x1fb  c") == "a\x1fb c"
    assert short(("a\x1fb c d e f g h i",)) is None
    prose = ProseBlock(prose=ProseText(text="\x1f hi \x1f"))
    assert canvas_markdown(
        Canvas(title="t", blocks=FrozenList((prose,)))
    ).endswith("\x1f hi \x1f\n")


def test_a_canvas_key_names_its_issue() -> None:
    key = CanvasKey(ProjectId("000001"), IssueId("7"), CanvasName("design"))
    assert issue_key(key) == IssueKey(ProjectId("000001"), IssueId("7"))
