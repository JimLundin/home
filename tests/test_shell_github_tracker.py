from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.given import Listed
from home.core.flow.root import load
from home.core.flow.snapshot import Inputs, Snapshot, snapshot_of
from home.core.flow.vocabulary import Flow
from home.core.project import Project, listed
from home.core.refusal import Refused
from home.shell.github.client import Host
from home.shell.github.tracker import cataloged, connected, connecting
from tests.github_mapping import FLOW_PATH
from tests.helpers import no_pause
from tests.scripted_server import Exchange, serving

EMPTY_LISTING = '{"data": {"repository": {"issues": {"pageInfo": {"hasNextPage": false, "endCursor": null}, "nodes": []}}}}'

EMPTY_BOARD = '{"data": {"node": {"items": {"pageInfo": {"hasNextPage": false, "endCursor": null}, "nodes": []}}}}'

BEARER = "bearer-fixture"


KEYS = FrozenOrderedDict({
    "bare": "7w85jb",
    "other": "7w85jc",
    "work": "7w85jw",
    "elsewhere": "7w85je",
})


ROOTS = FrozenOrderedDict({
    "bare": "b" * 40,
    "other": "c" * 40,
    "work": "d" * 40,
    "elsewhere": "e" * 40,
})


def _project(name: str, backends: str = "") -> str:
    key = KEYS.get(name, "")
    return f'\n[projects.{key}]\nname = "{name}"\ntitle = "{name}"\nroot = "{ROOTS.get(name, "")}"\n{backends.replace("KEY", str(key))}'


def _tracker(resource: str, board: str = "") -> str:
    return f'[projects.KEY.backends.tracker]\nadapter = "github"\nresource = "{resource}"\n{board}'


BOARDED = _tracker("owner/work", 'board = "PVT_work"\n')

COLOURED = _tracker(
    "owner/work", 'board = "PVT_work"\noptions = "colour = 1"\n'
)

UNBOARDED = _tracker("owner/work")


def _flow() -> Flow:
    loaded = load(FLOW_PATH.read_text())
    assert isinstance(loaded, Flow)
    return loaded


def _home(*projects: str) -> Snapshot:
    text = FLOW_PATH.read_text() + "".join(projects)
    return snapshot_of(Inputs(_flow(), listed(text)))


def _host(endpoint: str = "http://127.0.0.1:9") -> Host:
    return Host(BEARER, endpoint, pause=no_pause)


def _named(home: Snapshot, name: str) -> Project:
    found = home.project(name)
    assert found is not None
    return found


def test_a_project_without_a_github_tracker_is_refused_by_name() -> None:
    home = _home(_project("bare"))
    assert connected(home, _host(), _named(home, "bare")) == Refused(
        "bare has no GitHub tracker"
    )


def test_a_project_without_a_board_is_told_how_to_make_one() -> None:
    home = _home(_project("work", UNBOARDED))
    assert connected(home, _host(), _named(home, "work")) == Refused(
        "the tracker of work: it has no board"
    )


def test_a_connected_project_carries_its_clients_board_and_reading() -> None:
    home = _home(_project("work", BOARDED))
    work = _named(home, "work")
    host = _host()
    tracker = connected(home, host, work)
    assert not isinstance(tracker, Refused)
    assert tracker.board == "PVT_work"
    assert tracker.endpoint == host.endpoint
    assert tracker.reading.project == work.key
    assert tracker.reading.ids == home.ids
    assert tracker.issues.repository.owner == "owner"


def test_a_project_the_home_does_not_know_is_refused() -> None:
    home = _home(_project("work", BOARDED))
    other = _home(_project("elsewhere", BOARDED))
    refused = connected(home, _host(), _named(other, "elsewhere"))
    assert refused == Refused(
        'the tracker of elsewhere: unknown project "elsewhere"'
    )


def test_the_catalogue_lists_each_tracked_project_and_skips_the_rest() -> None:
    home = _home(_project("bare"), _project("work", BOARDED))
    with serving([
        Exchange(
            "POST",
            "/graphql",
            EMPTY_BOARD,
            f"Bearer {BEARER}",
            "items(first: 100",
        ),
        Exchange(
            "POST",
            "/graphql",
            EMPTY_LISTING,
            f"Bearer {BEARER}",
            "issues(first: 100",
        ),
    ]) as server:
        held, found, _ = cataloged(home, connecting(_host(server.endpoint)))
    work = _named(home, "work").key
    assert found == FrozenList([Listed(work, FrozenList())])
    assert list(held.partial) == []


def test_a_listing_the_tracker_rejects_leaves_its_project_partial() -> None:
    home = _home(_project("work", BOARDED))
    with serving([]) as server:
        held, found, _ = cataloged(home, connecting(_host(server.endpoint)))
    work = _named(home, "work").key
    assert found == FrozenList([
        Listed(
            work,
            Refused(
                "the tracker of work: issue or tracker unavailable or inaccessible"
            ),
        )
    ])
    assert list(held.partial) == [work]


def test_a_tracker_with_an_unknown_option_is_refused_with_its_project() -> None:
    home = _home(_project("work", COLOURED))
    work = _named(home, "work")
    refused = connected(home, _host(), work)
    assert isinstance(refused, Refused)
    assert refused.reason.startswith("the tracker of work: ")
    held, found, _ = cataloged(home, connecting(_host()))
    assert found == FrozenList([Listed(work.key, refused)])
    assert list(held.partial) == [work.key]


def test_a_missing_token_refuses_every_project_with_its_reason() -> None:
    home = _home(_project("work", BOARDED))
    work = _named(home, "work")
    lacking = Refused("no GitHub token")
    assert connecting(lacking)(home, work) == lacking
    held, found, _ = cataloged(home, connecting(lacking))
    assert found == FrozenList([Listed(work.key, lacking)])
    assert list(held.partial) == [work.key]


def test_a_catalogue_aimed_at_one_project_leaves_the_others_unread() -> None:
    home = _home(_project("work", BOARDED), _project("other", BOARDED))
    with serving([
        Exchange(
            "POST",
            "/graphql",
            EMPTY_BOARD,
            f"Bearer {BEARER}",
            "items(first: 100",
        ),
        Exchange(
            "POST",
            "/graphql",
            EMPTY_LISTING,
            f"Bearer {BEARER}",
            "issues(first: 100",
        ),
    ]) as server:
        held, found, built = cataloged(
            home, connecting(_host(server.endpoint)), _named(home, "work").key
        )
    work = _named(home, "work").key
    other = _named(home, "other").key
    assert found == FrozenList([Listed(work, FrozenList())])
    assert list(built) == [work]
    assert list(held.partial) == [other]
