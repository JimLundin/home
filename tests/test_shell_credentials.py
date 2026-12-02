import os
import pwd
from pathlib import Path

lazy import pytest

from home.core.backend.root import CredentialRef, Selection
from home.core.github.access import AccessError, Repository, TokenKind
from home.core.refusal import Refused
from home.shell import credentials
from home.shell.credentials import HostCredentials
from home.shell.github.client import Client
from tests.local_github import listening, received, rsa_pem

NOW = 1_800_000_000

WORK = """
["host/work"]
repository = "owner/work"
["host/work".source]
kind = "fine_grained"
token = "controlled-test-token"
"""

BOARDS = """
["fleet/github-boards-owner"]
account = "Owner"
["fleet/github-boards-owner".source]
kind = "{kind}"
token = "board-token"
"""


def _selection(resource: str) -> Selection:
    return Selection("github", resource, CredentialRef("host/work"))


def _store(data: Path, text: str, mode: int = 0o600) -> Path:
    path = data / "project-credentials.toml"
    _ = path.write_text(text, "utf-8")
    path.chmod(mode)
    return path


def _connected(
    data: Path, resource: str = "owner/work"
) -> Client | AccessError:
    return credentials.connect(HostCredentials(data, NOW), _selection(resource))


def test_a_project_cannot_select_another_repositorys_host_credential(
    tmp_path: Path,
) -> None:
    path = _store(tmp_path, WORK)
    assert _connected(tmp_path, "other/repo") is AccessError.PERMISSION_DENIED
    assert (
        _connected(tmp_path, "owner/../repo")
        is AccessError.INVALID_CONFIGURATION
    )
    assert isinstance(_connected(tmp_path), Client)
    _ = path.write_text(
        WORK.replace("repository =", "expires_unix = 1\nrepository ="), "utf-8"
    )
    assert _connected(tmp_path) is AccessError.EXPIRED
    path.chmod(0o640)
    assert _connected(tmp_path) is AccessError.CREDENTIAL_STORE_UNAVAILABLE
    path.unlink()
    assert _connected(tmp_path) is AccessError.CREDENTIAL_MISSING


def test_a_connection_carries_the_token_kind_and_whether_it_may_write(
    tmp_path: Path,
) -> None:
    _ = _store(
        tmp_path, WORK.replace("repository", "write_issues = true\nrepository")
    )
    client = _connected(tmp_path)
    assert isinstance(client, Client)
    assert client.kind is TokenKind.FINE_GRAINED
    assert client.writes
    assert client.repository == Repository("owner", "work")


def test_a_selection_of_another_adapter_or_without_a_credential_is_refused(
    tmp_path: Path,
) -> None:
    _ = _store(tmp_path, WORK)
    host = HostCredentials(tmp_path, NOW)
    assert (
        credentials.connect(host, Selection("markdown", "owner/work"))
        is AccessError.INVALID_CONFIGURATION
    )
    assert (
        credentials.connect(host, Selection("github", "owner/work"))
        is AccessError.CREDENTIAL_MISSING
    )


def test_a_store_that_is_a_link_is_unavailable(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    target = _store(real, WORK)
    (tmp_path / "project-credentials.toml").symlink_to(target)
    assert _connected(tmp_path) is AccessError.CREDENTIAL_STORE_UNAVAILABLE


def test_a_store_that_is_not_a_regular_file_is_unavailable(
    tmp_path: Path,
) -> None:
    (tmp_path / "project-credentials.toml").mkdir()
    assert _connected(tmp_path) is AccessError.CREDENTIAL_STORE_UNAVAILABLE


def test_an_oversized_or_unreadable_store_is_unavailable(
    tmp_path: Path,
) -> None:
    path = _store(tmp_path, "#" * 1_048_577)
    assert _connected(tmp_path) is AccessError.CREDENTIAL_STORE_UNAVAILABLE
    _ = path.write_bytes(b"\xff\xfe")
    assert _connected(tmp_path) is AccessError.CREDENTIAL_STORE_UNAVAILABLE


def test_a_malformed_store_or_entry_is_an_invalid_configuration(
    tmp_path: Path,
) -> None:
    path = _store(tmp_path, "not toml [")
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION
    _ = path.write_text(WORK + "unknown = 1\n", "utf-8")
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION
    _ = path.write_text(WORK.replace("fine_grained", "ssh_agent"), "utf-8")
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION


def test_an_ssh_agent_entry_is_checked_for_expiry_and_binding_first(
    tmp_path: Path,
) -> None:
    agent = WORK.replace('kind = "fine_grained"', 'kind = "ssh_agent"').replace(
        'token = "controlled-test-token"', 'host_key = "key"'
    )
    path = _store(tmp_path, agent)
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION
    _ = path.write_text(
        agent.replace("repository =", "expires_unix = 1\nrepository ="), "utf-8"
    )
    assert _connected(tmp_path) is AccessError.EXPIRED
    _ = path.write_text(agent.replace("owner/work", "other/repo"), "utf-8")
    assert _connected(tmp_path) is AccessError.PERMISSION_DENIED


def test_another_entry_being_unreadable_does_not_hide_the_selected_one(
    tmp_path: Path,
) -> None:
    _ = _store(tmp_path, WORK + '\n["other"]\nsource = 1\n')
    assert isinstance(_connected(tmp_path), Client)


def test_a_credential_names_a_missing_entry(tmp_path: Path) -> None:
    _ = _store(tmp_path, WORK.replace("host/work", "host/else"))
    assert _connected(tmp_path) is AccessError.CREDENTIAL_MISSING


def test_an_entry_binds_exactly_one_of_repository_and_account(
    tmp_path: Path,
) -> None:
    path = _store(
        tmp_path,
        WORK.replace("repository =", 'account = "owner"\nrepository ='),
    )
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION
    _ = path.write_text(WORK.replace('repository = "owner/work"', ""), "utf-8")
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION
    _ = path.write_text(WORK.replace("owner/work", "owner/.."), "utf-8")
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION


def test_a_token_with_forbidden_characters_is_refused(tmp_path: Path) -> None:
    _ = _store(tmp_path, WORK.replace("controlled-test-token", "bad token"))
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION


def _installation(private_key: str) -> str:
    return f"""
["host/work"]
repository = "owner/work"
write_issues = true
["host/work".source]
kind = "installation"
app_id = 9
installation_id = 42
private_key = '''{private_key}'''
"""


def test_installation_credentials_connect_with_a_valid_key(
    tmp_path: Path,
) -> None:
    _ = _store(tmp_path, _installation(rsa_pem()))
    client = _connected(tmp_path)
    assert isinstance(client, Client)
    assert client.kind is TokenKind.INSTALLATION
    assert client.writes


def test_installation_credentials_with_an_invalid_key_are_refused(
    tmp_path: Path,
) -> None:
    _ = _store(tmp_path, _installation("not a key"))
    assert _connected(tmp_path) is AccessError.INVALID_CONFIGURATION


def test_a_connection_sends_its_token_as_a_bearer_authorization(
    tmp_path: Path,
) -> None:
    _ = _store(tmp_path, WORK)
    with listening() as server:
        client = credentials.connect(
            HostCredentials(tmp_path, NOW, server.endpoint),
            _selection("owner/work"),
        )
        assert isinstance(client, Client)
        _ = client.transport.request("GET", "/x", {}, None)
    (seen,) = received(server)
    assert seen.headers.get("authorization") == "Bearer controlled-test-token"


def test_an_oauth_connection_sends_its_token_as_a_bearer_authorization(
    tmp_path: Path,
) -> None:
    _ = _store(tmp_path, BOARDS.format(kind="oauth"))
    with listening() as server:
        client = credentials.connect_board(
            HostCredentials(tmp_path, NOW, server.endpoint),
            Repository("owner", "work"),
        )
        assert isinstance(client, Client)
        _ = client.transport.request("GET", "/x", {}, None)
    (seen,) = received(server)
    assert seen.headers.get("authorization") == "Bearer board-token"


def test_a_board_connection_needs_an_account_credential_of_the_owner(
    tmp_path: Path,
) -> None:
    host = HostCredentials(tmp_path, NOW)
    work = Repository("owner", "work")
    assert (
        credentials.connect_board(host, work) is AccessError.CREDENTIAL_MISSING
    )
    path = _store(tmp_path, BOARDS.format(kind="classic"))
    client = credentials.connect_board(host, work)
    assert isinstance(client, Client)
    assert client.kind is TokenKind.CLASSIC
    assert not client.writes
    assert (
        credentials.connect_board(host, Repository("another", "work"))
        is AccessError.CREDENTIAL_MISSING
    )
    _ = path.write_text(BOARDS.format(kind="oauth"), "utf-8")
    oauth = credentials.connect_board(host, work)
    assert isinstance(oauth, Client)
    assert oauth.kind is TokenKind.OAUTH
    _ = path.write_text(BOARDS.format(kind="fine_grained"), "utf-8")
    assert (
        credentials.connect_board(host, work)
        is AccessError.INVALID_CONFIGURATION
    )
    _ = path.write_text(
        BOARDS.format(kind="classic").replace("Owner", "someone"), "utf-8"
    )
    assert (
        credentials.connect_board(host, work) is AccessError.PERMISSION_DENIED
    )
    _ = path.write_text(
        BOARDS.format(kind="classic").replace(
            'account = "Owner"', 'repository = "owner/work"'
        ),
        "utf-8",
    )
    assert (
        credentials.connect_board(host, work) is AccessError.PERMISSION_DENIED
    )
    _ = path.write_text(
        BOARDS.format(kind="classic").replace(
            'account = "Owner"', 'expires_unix = 5\naccount = "Owner"'
        ),
        "utf-8",
    )
    assert credentials.connect_board(host, work) is AccessError.EXPIRED


def test_a_board_credential_is_named_after_the_lowercased_owner() -> None:
    assert credentials.board_credential(Repository("OwNer", "work")) == (
        CredentialRef("fleet/github-boards-owner")
    )


def test_the_data_dir_is_the_given_one_or_conductors_default() -> None:
    assert credentials.data_dir("/data", {}) == Path("/data")
    assert credentials.data_dir(
        None, {"XDG_DATA_HOME": "/share", "HOME": "/h"}
    ) == (Path("/share/conductor"))
    assert credentials.data_dir(
        None, {"XDG_DATA_HOME": "share", "HOME": "/h"}
    ) == (Path("/h/.local/share/conductor"))
    assert credentials.data_dir(None, {"HOME": "/h"}) == Path(
        "/h/.local/share/conductor"
    )


def test_an_unset_or_empty_home_falls_back_to_the_password_entry() -> None:
    passwd_home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    expected = passwd_home / ".local" / "share" / "conductor"
    assert credentials.data_dir(None, {}) == expected
    assert credentials.data_dir(None, {"HOME": ""}) == expected
    assert credentials.data_dir(None, {"XDG_DATA_HOME": "/share"}) == Path(
        "/share/conductor"
    )


def test_no_home_at_all_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(_user: int) -> pwd.struct_passwd:
        raise KeyError

    monkeypatch.setattr(pwd, "getpwuid", missing)
    assert credentials.data_dir(None, {}) == Refused(
        "no home directory to put the data dir in"
    )
