from dataclasses import replace

from ordered import FrozenList, FrozenOrderedDict

from home.core.canvas.root import (
    Canvas,
    CanvasFile,
    CanvasKey,
    CanvasName,
    canvas_name,
    canvas_parse,
    canvas_schema,
)
from home.core.canvas.stray import Held, Stray, StrayReason
from home.core.flow.change import (
    CanvasWrite,
    Mutation,
    MutationComment,
    MutationMove,
)
from home.core.flow.command import command, issue
from home.core.flow.given import (
    Checked,
    Fetched,
    Given,
    GivenCanvases,
    GivenCheck,
    GivenText,
    Listed,
)
from home.core.flow.run import Outcome, Work, run
from home.core.flow.vocabulary import Role
from home.core.issue.model import Text
from home.core.issue.observation import (
    Deleted,
    Invalid,
    Locator,
    Observation,
    Unavailable,
    Unreadable,
    Valid,
)
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
from tests.test_flow_command import words
from tests.test_flow_plan import BY, CONTEXT, FOLDER, NOW, SPEC, TASK, home
lazy from home.core.flow.snapshot import Snapshot

PROSE = '{"title": "Why a store", "blocks": [{"prose": {"text": "The core decides; the store **keeps**."}}]}'


def ran(
    line: str, supplied: Given | None = None, snapshot: Snapshot | None = None
) -> Outcome:
    seen = snapshot if snapshot is not None else home()
    parsed = command(words(line), seen)
    key = issue(parsed)
    found = None
    if key is not None:
        found = seen.observation(key.project, key.id) or Refused(
            f"no issue {key.id} in home"
        )
    return run(parsed, supplied, found, seen, CONTEXT)


def body_of_change(outcome: Outcome) -> str:
    (change,) = outcome.changes
    body = change.observation.body()
    assert body is not None
    return body.text()


def mutations_of(outcome: Outcome) -> FrozenList[Mutation]:
    (change,) = outcome.changes
    return change.mutations


def canvas_key(name: str) -> CanvasKey:
    named = canvas_name(name)
    assert isinstance(named, CanvasName)
    return CanvasKey(FOLDER, TASK, named)


def parsed_canvas(text: str) -> Canvas:
    canvas = canvas_parse(text)
    assert isinstance(canvas, Canvas)
    return canvas


def fetched(name: str, title: str) -> Fetched:
    canvas = parsed_canvas(PROSE.replace("Why a store", title))
    return Fetched(canvas_key(name), CanvasFile(NOW, BY, canvas))


def test_a_body_from_a_file_is_the_text_the_shell_read() -> None:
    line = f"issue body home {TASK} --file why.md"
    written = ran(line, GivenText("Read from a file.\n"))
    assert not written.failed
    assert "Read from a file.\n" in body_of_change(written)
    unread = ran(line, GivenText(Refused("why.md: not found")))
    assert unread == Outcome(output="home: why.md: not found\n", failed=True)
    assert ran(line).output == "home: why.md wasn't read\n"


def test_the_command_line_says_what_it_did_and_exits_by_how_it_went() -> None:
    wrote = ran(f"issue comment home {TASK} seen")
    _, code = wrote.ended(None)
    assert code == 0
    assert wrote.ended(Refused("disk full")) == ("home: disk full\n", 1)
    assert ran("issue").ended(None) == (
        'home: no command "issue". Run "home issue --help".\n',
        1,
    )


def test_a_wrong_command_is_refused_with_its_reason() -> None:
    wrong = ran("issue new elsewhere task T")
    assert wrong == Outcome(
        output="home: no project is called elsewhere\n", failed=True
    )


def test_a_found_issue_that_was_refused_is_the_whole_answer() -> None:
    seen = home()
    parsed = command(words(f"issue show home {TASK}"), seen)
    refused = run(parsed, None, Refused("denied"), seen, CONTEXT)
    assert refused == Outcome(output="home: denied\n", failed=True)


def test_a_new_issue_is_named_by_the_id_its_tracker_gave_it() -> None:
    seen = home()
    outcome = ran(
        f"issue new home task Wire-it parent={SPEC} blocked_by={TASK}",
        None,
        seen,
    )
    assert not outcome.failed, outcome.output
    assert outcome.output == "wrote home new\n"
    named = outcome.named(seen, FrozenList((IssueId("31"),)))
    assert named.output == "wrote home 31\n"
    assert outcome.named(seen, FrozenList((IssueId("new"),))) == outcome
    assert outcome.named(seen, FrozenList()) == outcome


def test_a_structural_problem_refuses_the_write() -> None:
    dangling = ran("issue new home task T parent=21")
    assert dangling.failed
    assert dangling.changes == FrozenList()
    assert "parent: 21 is no issue" in dangling.output
    undeclared = ran("issue new home task T severity=high")
    assert undeclared.failed
    assert 'severity: is not a field or relation of "task"' in undeclared.output


def test_a_missing_section_is_written_with_a_warning() -> None:
    outcome = ran(f"issue comment home {TASK} checked")
    assert not outcome.failed
    assert outcome.output == (
        f'wrote home {TASK}\nwarn   home {TASK}  lacks the section "Acceptance"\n'
    )
    assert mutations_of(outcome) == FrozenList((MutationComment("checked"),))


def test_a_move_posts_where_from_and_why_and_marks_an_unusual_one() -> None:
    usual = ran(f"issue move home {SPEC} stage slice --signed-off by the owner")
    assert MutationComment("stage spec→slice: signed off: by the owner") in (
        mutations_of(usual)
    )
    unusual = ran(
        f"issue move home {SPEC} stage land --signed-off skipping ahead"
    )
    assert not unusual.failed
    assert MutationComment(
        "stage spec→land: signed off: skipping ahead (unusual move)"
    ) in mutations_of(unusual)
    plain = ran(f"issue move home {TASK} status ready")
    assert not plain.failed
    assert not any(isinstance(m, MutationComment) for m in mutations_of(plain))
    unknown = ran(f"issue move home {TASK} status started")
    assert unknown.failed
    assert "no status is called started" in unknown.output


def test_a_spec_enters_a_sign_off_stage_only_signed_off() -> None:
    unsigned = ran(f"issue move home {SPEC} stage slice ready")
    assert unsigned == Outcome(
        output="home: entering the stage slice needs its sign-off; fix: add `--signed-off` once the owner has signed off\n",
        failed=True,
    )
    signed = ran(f"issue move home {SPEC} stage slice --signed-off")
    assert not signed.failed, signed.output


def test_a_stage_or_status_is_moved_not_set() -> None:
    outcome = ran(f"issue set home {TASK} status=done")
    assert outcome.failed
    assert outcome.changes == FrozenList()


def test_a_body_is_replaced() -> None:
    described = ran(f"issue body home {TASK} Wire it up.")
    assert not described.failed, described.output
    assert body_of_change(described) == "\nWire it up.\n"


def test_an_edit_to_an_issue_that_doesn_t_read_says_what_is_wrong_with_it() -> (
    None
):
    record = Unreadable(TASK, FOLDER, None, None, None, "title: is missing")
    seen = home().with_(Observation(Deleted(record)))
    outcome = ran(f"issue comment home {TASK} hello", None, seen)
    assert outcome == Outcome(
        output="home: 24 doesn't read as the flow declares: title: is missing\n",
        failed=True,
    )


def edited_on_the_tracker(snapshot: Snapshot) -> Observation:
    observed = snapshot.observation(FOLDER, TASK)
    assert observed is not None
    state = observed.state
    assert isinstance(state, Valid)
    issue = replace(state.issue, title="Edited on the tracker")
    return Observation(Valid(issue, state.body))


def planned_title(outcome: Outcome) -> str | None:
    (change,) = outcome.changes
    issue = change.observation.issue()
    return issue.title if issue is not None else None


def test_an_edit_plans_from_the_fresh_read_not_the_snapshot() -> None:
    seen = home()
    fresh = edited_on_the_tracker(seen)
    parsed = command(words(f"issue comment home {TASK} seen"), seen)
    outcome = run(parsed, None, fresh, seen, CONTEXT)
    assert not outcome.failed, outcome.output
    assert planned_title(outcome) == "Edited on the tracker"
    body = command(words(f"issue body home {TASK} --file why.md"), seen)
    replaced = run(body, GivenText("Text.\n"), fresh, seen, CONTEXT)
    assert not replaced.failed, replaced.output
    assert planned_title(replaced) == "Edited on the tracker"


def test_issues_are_listed_as_a_table_narrowed_by_filters() -> None:
    assert ran("issue list").output == (
        "project  number  kind  stage  status  title\n"
        "home     11      spec  spec   open    The flow\n"
        "home     24      task         open    Write it\n"
    )
    assert ran("issue list home --kind TASK").output == (
        "project  number  kind  stage  status  title\n"
        "home     24      task         open    Write it\n"
    )
    assert ran("issue list --status done").output == "no issues\n"
    assert ran("issue list --stage spec --label x").output == "no issues\n"
    assert ran("issue list --assignee x").output == "no issues\n"
    assert ran("issue list --milestone Beta").output == "no issues\n"


def test_a_listing_names_the_projects_that_were_not_read() -> None:
    seen = home().cataloged(FOLDER, Refused("denied"))
    listed = ran("issue list", snapshot=seen)
    assert listed.output == "no issues\nnot read: home\n"


def test_a_project_listing_omits_other_projects_not_read() -> None:
    seen = home().cataloged(FOLDER, Refused("denied"))
    assert "not read" not in ran("issue list other", snapshot=seen).output


def test_unreadable_issues_are_listed_unless_the_listing_is_narrowed() -> None:
    record = Unreadable(TASK, FOLDER, None, None, None, "gone dark")
    seen = home().with_(Observation(Invalid(record)))
    assert "unreadable" in ran("issue list", snapshot=seen).output
    narrowed = ran("issue list --kind spec", snapshot=seen)
    assert "unreadable" not in narrowed.output


def test_issues_are_listed_as_json() -> None:
    listing = ran("issue list home --json")
    assert not listing.failed
    assert listing.output.startswith('{\n  "records": [')


def test_an_issue_is_shown_readably_as_json_or_by_its_url() -> None:
    seen = home()
    shown = ran(f"issue show home {TASK}")
    assert not shown.failed
    assert shown.output.startswith(
        "home 24  Write it\nkind task  status open\n"
    )
    assert "parent: home 11\n" in shown.output
    as_json = ran(f"issue show home {TASK} --json")
    assert as_json.output.startswith('{\n  "record": {')
    missing = ran("issue show home 99")
    assert missing == Outcome(output="home: no issue 99 in home\n", failed=True)
    parsed = command(words(f"issue show home {TASK}"), seen)
    unseen = run(parsed, None, None, seen, CONTEXT)
    assert unseen.output == "home: the issue wasn't looked up\n"
    assert ran(f"issue show home {TASK} --web") == Outcome(
        output="home: home 24 has no URL\n", failed=True
    )


def test_a_shown_issue_tells_its_milestone_labels_assignees_and_url() -> None:
    seen = home()
    held = seen.observation(FOLDER, TASK)
    assert held is not None
    issue = held.issue()
    body = held.body()
    assert issue is not None
    assert body is not None
    richer = replace(
        issue,
        fields=FrozenOrderedDict({**issue.fields, "milestone": Text("Beta")}),
        labels=FrozenList(("bug", "ui")),
        assignees=FrozenList(("jim",)),
    )
    located = replace(
        held,
        state=Valid(richer, body),
        locator=Locator("o/r", "https://x.test/24"),
    )
    parsed = command(words(f"issue show home {TASK}"), seen)
    text = run(parsed, None, located, seen, CONTEXT).output
    assert "milestone: Beta\nlabels: bug, ui\nassignees: jim\n" in text
    assert "url: https://x.test/24\n" in text
    web = command(words(f"issue show home {TASK} --web"), seen)
    opened = run(web, None, located, seen, CONTEXT)
    assert opened == Outcome(
        output="https://x.test/24\n", web="https://x.test/24"
    )


def test_an_unavailable_issue_is_shown_and_fails() -> None:
    record = Unreadable(TASK, FOLDER, None, None, None, "gone dark")
    seen = home()
    parsed = command(words(f"issue show home {TASK}"), seen)
    outcome = run(parsed, None, Observation(Unavailable(record)), seen, CONTEXT)
    assert outcome.failed
    assert outcome.output == "home 24  gone dark\n"


def test_starting_an_issue_moves_it_to_active_and_names_its_branch() -> None:
    started = ran(f"issue start home {TASK}")
    assert not started.failed
    assert started.output.startswith("wrote home 24\n")
    assert started.work == Work(
        IssueKey(FOLDER, TASK), "issue/24-write-it", FrozenList(("@me",))
    )
    (change,) = started.changes
    assert any(
        isinstance(mutation, MutationMove) for mutation in change.mutations
    )


def test_starting_is_refused_when_the_flow_has_no_active_status() -> None:
    seen = home()
    flow = seen.flow
    assert not isinstance(flow, Refused)
    idle = FrozenList(
        status
        for status in flow.default_board
        if status.role is not Role.ACTIVE
    )
    bare = replace(seen, flow=replace(flow, default_board=idle))
    refused = ran(f"issue start home {TASK}", snapshot=bare)
    assert refused.failed
    assert refused.work is None
    assert ran("issue start home 99").failed


def test_starting_is_refused_when_the_flow_is_not_loaded() -> None:
    seen = replace(home(), flow=Refused("no flow"))
    assert ran(f"issue start home {TASK}", snapshot=seen).failed


def test_assigning_an_issue_names_who_to_assign() -> None:
    assigned = ran(f"issue assign home {TASK} jim")
    assert assigned == Outcome(
        output="assigned home 24\n",
        work=Work(IssueKey(FOLDER, TASK), None, FrozenList(("jim",))),
    )


def test_a_check_reports_the_home_and_what_the_shell_gathered() -> None:
    assert ran("check") == Outcome(
        output="warn   home 24  lacks the section \"Acceptance\"\nerror  canvases: the store's canvases weren't read\n1 errors, 1 warnings\n",
        failed=True,
    )
    checked = Checked(
        Held(
            FrozenList((fetched("tree", "Tree"),)),
            FrozenList((Stray("home 24 note", StrayReason.UNNAMED),)),
        ),
        FrozenList(("the tracker of other: offline",)),
        FrozenList((Listed(FOLDER, Refused("denied")),)),
    )
    assert ran("check", GivenCheck(checked)) == Outcome(
        output='warn   home 24  lacks the section "Acceptance"\nerror  home 24 note  isn\'t a canvas: name it in lowercase words joined by `-`, or move it out of the issue\nerror  the tracker of other: offline\nerror  home  denied\n3 errors, 1 warnings\n',
        failed=True,
    )


def test_a_check_of_a_home_whose_canvases_are_all_valid_reports_nothing_new() -> (
    None
):
    checked = Checked(
        Held(FrozenList((fetched("tree", "Tree"),))), FrozenList(), FrozenList()
    )
    assert ran("check", GivenCheck(checked)) == Outcome(
        output='warn   home 24  lacks the section "Acceptance"\n0 errors, 1 warnings\n'
    )


def test_a_canvas_put_writes_the_canvas_under_its_key_stamped_by_who_put_it() -> (
    None
):
    outcome = ran(f"canvas put home {TASK} why-a-store", GivenText(PROSE))
    canvas = parsed_canvas(PROSE)
    assert outcome == Outcome(
        output=f"wrote canvas why-a-store of home {TASK}\n",
        canvases=FrozenList((
            CanvasWrite(canvas_key("why-a-store"), CanvasFile(NOW, BY, canvas)),
        )),
    )


def test_a_canvas_put_that_cannot_write_says_why() -> None:
    unknown = ran("canvas put home 99 why", GivenText(PROSE))
    assert unknown == Outcome(output="home: no issue 99 in home\n", failed=True)
    bad = ran(f"canvas put home {TASK} why", GivenText('{"title": "t"}'))
    assert bad.failed
    assert bad.canvases == FrozenList()
    assert bad.output.startswith(
        f"home: canvas why of home {TASK}: not a canvas: "
    )
    unread = ran(
        f"canvas put home {TASK} why --file why.json",
        GivenText(Refused("why.json: not found")),
    )
    assert unread == Outcome(output="home: why.json: not found\n", failed=True)
    assert ran(f"canvas put home {TASK} why").output == (
        "home: stdin wasn't read\n"
    )


def test_a_canvas_put_of_a_drawing_that_breaks_a_rule_writes_nothing() -> None:
    long_label = (
        '{"title": "Design", "blocks": [{"diagram": {"nodes": [{"id": "core", '
        '"label": "the core decides what every store keeps and how", "step": 1}], '
        '"edges": [], "groups": [{"id": "shell", "label": "Shell"}]}}]}'
    )
    outcome = ran(f"canvas put home {TASK} design", GivenText(long_label))
    assert outcome == Outcome(
        output=f"home: canvas design of home {TASK}: the label `the core decides what every store keeps and how` is over 8 words: put the detail in prose\n",
        failed=True,
    )
    path = (
        '{"title": "A task", "blocks": [{"statechart": {"states": [{"id": "a", "label": "A"}, '
        '{"id": "b", "label": "B"}], "start": "a", "transitions": [{"from": "a", "to": "b", "event": "go"}], '
        '"path": ["a", "b"]}}]}'
    )
    drawn = ran(f"canvas put home {TASK} turn", GivenText(path))
    assert not drawn.failed, drawn.output
    assert len(drawn.canvases) == 1


def test_a_canvas_show_prints_the_canvases_as_markdown() -> None:
    one = ran(
        f"canvas show home {TASK} why-a-store",
        GivenCanvases(
            Held(FrozenList((fetched("why-a-store", "Why a store"),)))
        ),
    )
    assert one == Outcome(
        output="# Why a store\n\nThe core decides; the store **keeps**.\n"
    )
    every = ran(
        f"canvas show home {TASK}",
        GivenCanvases(
            Held(
                FrozenList((
                    fetched("first", "First"),
                    fetched("second", "Second"),
                ))
            )
        ),
    )
    assert every.output == (
        "# First\n\nThe core decides; the store **keeps**.\n\n"
        "# Second\n\nThe core decides; the store **keeps**.\n"
    )


def test_a_canvas_show_of_a_name_the_store_lacks_or_that_fails_says_so() -> (
    None
):
    nothing = GivenCanvases(Held())
    missing = ran(f"canvas show home {TASK} gone", nothing)
    assert missing == Outcome(
        output=f"home: no canvas is called gone on home {TASK}\n", failed=True
    )
    none = ran(f"canvas show home {TASK}", nothing)
    assert none == Outcome(output=f"home {TASK} has no canvases\n")
    failing = ran(
        f"canvas show home {TASK}", GivenCanvases(Refused("projects: denied"))
    )
    assert failing == Outcome(output="home: projects: denied\n", failed=True)
    assert ran(f"canvas show home {TASK}").output == (
        f"home: the canvases of home {TASK} weren't fetched\n"
    )


def test_a_canvas_show_reports_each_canvas_it_cannot_read() -> None:
    broken = Fetched(canvas_key("bad"), Refused("not a canvas"))
    absent = Fetched(canvas_key("none"), None)
    stray = Stray("home 24 note", StrayReason.UNNAMED)
    held = Held(
        FrozenList((fetched("good", "Good"), broken, absent)),
        FrozenList((stray,)),
    )
    outcome = ran(f"canvas show home {TASK}", GivenCanvases(held))
    assert outcome.failed
    assert outcome.output == (
        "# Good\n\nThe core decides; the store **keeps**.\n"
        f"home: canvas bad of home {TASK}: not a canvas\n"
        f"home: home 24 note: {StrayReason.UNNAMED}\n"
    )


def test_a_canvas_schema_prints_the_schema_canvas_put_reads() -> None:
    assert ran("canvas schema") == Outcome(output=canvas_schema())
