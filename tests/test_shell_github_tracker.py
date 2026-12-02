lazy from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.given import Listed
from home.core.flow.root import load
from home.core.flow.snapshot import Inputs, Snapshot, snapshot_of
from home.core.flow.vocabulary import Flow
from home.core.project import Project, listed
from home.core.refusal import Refused
from home.shell.credentials import HostCredentials
from home.shell.github.tracker import cataloged, connected, connecting
from tests.github_mapping import FLOW_PATH
from tests.scripted_server import Exchange, serving

NOW = 1_800_000_000

FIRST_PAGE = "/repos/owner/work/issues?state=all&sort=created&direction=asc&per_page=100&page=1"

CREDENTIALS = """
["host/work"]
repository = "owner/work"
["host/work".source]
kind = "fine_grained"
token = "issues-fixture"

["fleet/github-boards-owner"]
account = "owner"
["fleet/github-boards-owner".source]
kind = "classic"
token = "boards-fixture"
"""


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


def _tracker(
    resource: str, board: str = "", credential: str = "host/work"
) -> str:
    return f'[projects.KEY.backends.tracker]\nadapter = "github"\nresource = "{resource}"\ncredential = "{credential}"\n{board}'


BOARDED = _tracker("owner/work", 'board = "PVT_work"\n')

COLOURED = _tracker(
    "owner/work", 'board = "PVT_work"\noptions = "colour = 1"\n'
)

UNBOARDED = _tracker("owner/work")

UNCREDENTIALED = _tracker("owner/other", 'board = "PVT_other"\n', "host/other")

LOCAL = (
    '[projects.KEY.backends.version_control]\nadapter = "git"\nresource = "x"\n'
)


def _flow() -> Flow:
    loaded = load(FLOW_PATH.read_text())
    assert isinstance(loaded, Flow)
    return loaded


def _home(*projects: str) -> Snapshot:
    text = FLOW_PATH.read_text() + "".join(projects)
    return snapshot_of(Inputs(_flow(), listed(text)))


def _host(
    tmp_path: Path, endpoint: str = "http://127.0.0.1:9"
) -> HostCredentials:
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    store = data / "project-credentials.toml"
    _ = store.write_text(CREDENTIALS)
    store.chmod(0o600)
    return HostCredentials(data, NOW, endpoint)


def _named(home: Snapshot, name: str) -> Project:
    found = home.project(name)
    assert found is not None
    return found


def test_a_project_without_a_github_tracker_is_refused_by_name(
    tmp_path: Path,
) -> None:
    home = _home(_project("bare"))
    assert connected(home, _host(tmp_path), _named(home, "bare")) == Refused(
        "bare has no GitHub tracker"
    )


def test_a_project_without_a_board_is_told_how_to_make_one(
    tmp_path: Path,
) -> None:
    home = _home(_project("work", UNBOARDED))
    assert connected(home, _host(tmp_path), _named(home, "work")) == Refused(
        "the tracker of work: it has no board; `home project board work` makes one"
    )


def test_a_missing_credential_is_named_with_the_tracker(tmp_path: Path) -> None:
    home = _home(_project("other", UNCREDENTIALED))
    assert connected(home, _host(tmp_path), _named(home, "other")) == Refused(
        "the tracker of other: host credential is missing"
    )


def test_a_missing_board_credential_is_named_with_the_tracker(
    tmp_path: Path,
) -> None:
    home = _home(_project("work", BOARDED))
    host = _host(tmp_path)
    _ = host.data.joinpath("project-credentials.toml").write_text(
        next(iter(CREDENTIALS.split("\n\n")))
    )
    assert connected(home, host, _named(home, "work")) == Refused(
        "the tracker of work: host credential is missing"
    )


def test_a_connected_project_carries_its_clients_board_and_reading(
    tmp_path: Path,
) -> None:
    home = _home(_project("work", BOARDED))
    work = _named(home, "work")
    host = _host(tmp_path)
    tracker = connected(home, host, work)
    assert not isinstance(tracker, Refused)
    assert tracker.board == "PVT_work"
    assert tracker.endpoint == host.endpoint
    assert tracker.reading.project == work.key
    assert tracker.reading.ids == home.ids
    assert tracker.issues.repository.owner == "owner"


def test_a_project_the_home_does_not_know_is_refused(tmp_path: Path) -> None:
    home = _home(_project("work", BOARDED))
    other = _home(_project("elsewhere", BOARDED))
    refused = connected(home, _host(tmp_path), _named(other, "elsewhere"))
    assert refused == Refused(
        'the tracker of elsewhere: unknown project "elsewhere"'
    )


def test_the_catalogue_lists_each_tracked_project_and_skips_the_rest(
    tmp_path: Path,
) -> None:
    home = _home(
        _project("bare", LOCAL),
        _project("other", UNCREDENTIALED),
        _project("work", BOARDED),
    )
    with serving([
        Exchange("GET", FIRST_PAGE, "[]", "Bearer issues-fixture")
    ]) as server:
        held, found, _ = cataloged(
            home, connecting(_host(tmp_path, server.endpoint))
        )
    work = _named(home, "work").key
    other = _named(home, "other").key
    assert found == FrozenList([
        Listed(
            other, Refused("the tracker of other: host credential is missing")
        ),
        Listed(work, FrozenList()),
    ])
    assert list(held.partial) == [other]


def test_a_listing_the_tracker_rejects_leaves_its_project_partial(
    tmp_path: Path,
) -> None:
    home = _home(_project("work", BOARDED))
    with serving([]) as server:
        held, found, _ = cataloged(
            home, connecting(_host(tmp_path, server.endpoint))
        )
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


def test_a_tracker_with_an_unknown_option_is_refused_with_its_project(
    tmp_path: Path,
) -> None:
    home = _home(_project("work", COLOURED))
    work = _named(home, "work")
    refused = connected(home, _host(tmp_path), work)
    assert isinstance(refused, Refused)
    assert refused.reason.startswith("the tracker of work: ")
    held, found, _ = cataloged(home, connecting(_host(tmp_path)))
    assert found == FrozenList([Listed(work.key, refused)])
    assert list(held.partial) == [work.key]


def test_a_missing_data_dir_refuses_every_project_with_its_reason() -> None:
    home = _home(_project("work", BOARDED))
    work = _named(home, "work")
    lacking = Refused("no data dir")
    assert connecting(lacking)(home, work) == lacking
    held, found, _ = cataloged(home, connecting(lacking))
    assert found == FrozenList([Listed(work.key, lacking)])
    assert list(held.partial) == [work.key]
