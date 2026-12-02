from home.core.canvas.code import CodeRef
from home.core.canvas.root import canvas_parse


def test_a_path_alone_links_to_the_path() -> None:
    assert CodeRef(path="a.py").link() == "[a.py](a.py)"


def test_one_line_is_anchored_to_that_line() -> None:
    assert CodeRef(path="a.py", lines=(7, 7)).link() == "[a.py:7](a.py#L7)"


def test_a_range_of_lines_is_anchored_from_first_to_last() -> None:
    assert CodeRef(path="a.py", lines=(3, 9)).link() == "[a.py:3-9](a.py#L3-L9)"


def test_a_commit_is_named_after_the_lines() -> None:
    assert (
        CodeRef(path="a.py", lines=(3, 9), commit="abc").link()
        == "[a.py:3-9 at abc](a.py#L3-L9)"
    )


def test_absent_lines_and_commit_are_left_out_of_the_json() -> None:
    assert CodeRef(path="a.py").model_dump_json() == '{"path":"a.py"}'
    assert (
        CodeRef(path="a.py", lines=(1, 2), commit="c").model_dump_json()
        == '{"path":"a.py","lines":[1,2],"commit":"c"}'
    )


def test_a_code_block_reads_with_optional_lines_and_commit() -> None:
    text = '{"title": "t", "blocks": [{"code": {"path": "a.py", "lines": [1, 2]}}]}'
    assert not isinstance(canvas_parse(text), str)
    assert CodeRef.model_validate_json(
        '{"path": "a.py", "lines": [1, 2]}'
    ) == CodeRef(path="a.py", lines=(1, 2))
