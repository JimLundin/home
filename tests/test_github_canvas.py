from ordered import FrozenList

from home.core.canvas.root import (
    Canvas,
    CanvasName,
    Json,
    ProseBlock,
    ProseText,
    canvas_name,
    canvas_new,
)
from home.core.canvas.stray import Held, Stray, StrayReason
from home.core.clock import UnixMillis
from home.core.github.canvas import (
    LIMIT,
    Found,
    ReadCanvas,
    ReadStray,
    TooLong,
    canvas_comment,
    canvas_found,
    canvas_marked,
    canvas_read,
    canvas_write,
)
from home.core.issue.comment import (
    Comment,
    CommentCreate,
    CommentEdit,
    IssueComment,
)
from home.core.issue_ids import IssueId

ISSUE = IssueId("1")

OTHER = IssueId("2")


def canvas(text: str) -> Canvas:
    built = canvas_new("Why a store", (ProseBlock(prose=ProseText(text=text)),))
    assert isinstance(built, Canvas)
    return built


def name(text: str) -> CanvasName:
    named = canvas_name(text)
    assert isinstance(named, CanvasName)
    return named


def written(by: str) -> str:
    body = canvas_comment(name("design"), by, canvas("The core decides."))
    assert isinstance(body, str)
    return body


def kept(by: str) -> ReadCanvas:
    return ReadCanvas(name("design"), by, canvas("The core decides."))


def on(identity: str, body: str) -> Comment:
    return Comment(
        identity,
        f"https://github.com/owner/work/issues/1#issuecomment-{identity}",
        body,
        UnixMillis(1),
        UnixMillis(int(identity)),
        "",
    )


def test_a_canvas_comment_opens_with_its_marker_then_the_markdown_then_the_data() -> (
    None
):
    assert written("devbox·claude") == (
        "<!-- conductor-canvas\n"
        "name: design\n"
        'by: "devbox·claude"\n'
        "\n"
        "-->\n"
        "_Conductor keeps this canvas here, and `home canvas put` rewrites this comment on every put, so an edit to it is lost._\n"
        "\n"
        "# Why a store\n"
        "\n"
        "The core decides.\n"
        "\n"
        "<details>\n"
        "<summary>Canvas data</summary>\n"
        "\n"
        "```json\n"
        '{\n  "title": "Why a store",\n  "blocks": [\n    {\n      "prose": {\n        "text": "The core decides."\n      }\n    }\n  ]\n}\n'
        "```\n"
        "\n"
        "</details>\n"
    )


def test_a_canvas_comment_reads_back_as_its_name_signer_and_canvas() -> None:
    by = "host --> <b>·cli\n"
    assert canvas_read(written(by)) == kept(by)


def test_an_edit_to_the_markdown_on_github_leaves_the_canvas_as_it_was() -> (
    None
):
    edited = (
        written("devbox·claude")
        .replace(
            "The core decides.\n\n<details>", "Edited by hand.\n\n<details>"
        )
        .replace("\n", "\r\n")
    )
    assert canvas_read(edited) == kept("devbox·claude")


def test_a_comment_without_the_marker_is_no_canvas() -> None:
    assert canvas_read("A person's note") is None


def test_a_marked_comment_whose_name_doesnt_parse_or_whose_marker_doesnt_close_is_a_stray() -> (
    None
):
    good = written("devbox·claude")
    assert canvas_read(
        good.replace("name: design", "name: Design Tree")
    ) == ReadStray(StrayReason.UNNAMED)
    assert canvas_read(good.replace("name: design\n", "")) == ReadStray(
        StrayReason.UNNAMED
    )
    assert canvas_read(good.replace("\n-->\n", "\n")) == ReadStray(
        StrayReason.UNREADABLE
    )


def broken(text: str) -> bool:
    match canvas_read(text):
        case ReadCanvas(name=named, canvas=Json()):
            return named == name("design")
        case _:
            return False


def test_a_marked_comment_of_a_readable_name_is_that_canvas_broken_when_its_data_or_signer_doesnt_read() -> (
    None
):
    good = written("devbox·claude")
    data = good.index("<details>")
    head, _, _ = good.partition("```json\n")
    assert broken(good[:data])
    assert broken(f"{head}```json\n{{}}\n```\n\n</details>\n")
    assert broken(good.replace('"title"', "title"))
    assert broken(good.replace('by: "devbox·claude"\n', ""))
    assert broken(good.replace('"devbox·claude"', '"devbox·claude" x'))


def test_a_canvas_whose_comment_passes_github_s_limit_fails_with_its_size() -> (
    None
):
    long = canvas("word " * (LIMIT // 4))
    refused = canvas_comment(name("design"), "devbox·claude", long)
    assert isinstance(refused, TooLong)
    assert refused.size > LIMIT
    assert str(refused) == (
        f"its comment would be {refused.size} characters, over GitHub's limit of 65536: split the canvas"
    )


def test_a_put_edits_the_comment_holding_its_name_broken_or_not_and_otherwise_creates_one() -> (
    None
):
    good = written("devbox·claude")
    data = good.index("<details>")
    body = "the new comment"
    assert canvas_write(
        (on("1", "A note"), on("2", good)), name("design"), body
    ) == CommentEdit("2", body)
    assert canvas_write(
        (on("3", good[:data]),), name("design"), body
    ) == CommentEdit("3", body)
    assert canvas_write((on("4", good),), name("plan"), body) == CommentCreate(
        body
    )


def test_marked_keeps_the_comments_holding_the_canvas_marker() -> None:
    good = written("devbox·claude")
    marked = IssueComment(ISSUE, on("1", good.replace("\n", "\r\n")))
    plain = IssueComment(ISSUE, on("2", "A note"))
    assert canvas_marked((plain, marked)) == FrozenList((marked,))


def test_found_holds_each_canvas_once_and_every_stray_ordered_by_issue_and_name() -> (
    None
):
    good = written("devbox·claude")
    plan = good.replace("name: design", "name: plan")
    comments = (
        IssueComment(OTHER, on("5", good)),
        IssueComment(ISSUE, on("6", plan)),
        IssueComment(ISSUE, on("7", good)),
        IssueComment(ISSUE, on("8", good)),
        IssueComment(ISSUE, on("9", "A note")),
        IssueComment(ISSUE, on("10", good.replace("name: design", "name: A"))),
    )
    expected = canvas("The core decides.")
    held = canvas_found(comments, None)
    assert held == Held(
        FrozenList((
            Found(
                ISSUE, name("design"), "devbox·claude", UnixMillis(7), expected
            ),
            Found(
                ISSUE, name("plan"), "devbox·claude", UnixMillis(6), expected
            ),
            Found(
                OTHER, name("design"), "devbox·claude", UnixMillis(5), expected
            ),
        )),
        FrozenList((
            Stray(on("8", "").url, StrayReason.REPEATED),
            Stray(on("10", "").url, StrayReason.UNNAMED),
        )),
    )


def test_found_for_one_issue_ignores_the_others() -> None:
    good = written("devbox·claude")
    comments = (
        IssueComment(OTHER, on("5", good)),
        IssueComment(ISSUE, on("6", good)),
    )
    held = canvas_found(comments, ISSUE)
    assert [each.issue for each in held.canvases] == [ISSUE]
    assert held.strays == FrozenList()


def test_a_signer_with_unicode_line_separators_reads_back() -> None:
    assert canvas_read(written("a\u2028b\u0085c")) == kept("a\u2028b\u0085c")
