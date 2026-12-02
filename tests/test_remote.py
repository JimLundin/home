import pytest

from home.core.remote import normal


def test_a_network_remote_is_the_same_repository_in_any_form() -> None:
    assert normal("https://GitHub.com/JimLundin/conductor.git") == normal(
        "git@github.com:JimLundin/conductor"
    )
    assert normal("ssh://git@github.com/JimLundin/conductor/") == normal(
        "https://user:secret@github.com/JimLundin/conductor.git?ref=main#top"
    )
    assert (
        normal("https://github.com/JimLundin/conductor.git")
        == "network:github.com/JimLundin/conductor"
    )


def test_repository_identity_preserves_local_and_network_path_case() -> None:
    assert normal("https://github.com/JimLundin/conductor.git") != normal(
        "https://github.com/jimlundin/conductor.git"
    )
    assert normal("/srv/a@Home.git") != normal("/srv/a@home.git")
    assert normal("/srv/a@Home.git") != normal("/srv/Home.git")


@pytest.mark.parametrize(
    "remote",
    [
        "/srv/work.git",
        "../work",
        "file:///srv/work.git",
        "FILE://host/srv/work.git",
        "C:\\work\\repository",
        "C:/work/repository",
        "work",
        ":work",
    ],
)
def test_a_path_is_a_local_remote_kept_as_written(remote: str) -> None:
    assert normal(remote) == f"local:{remote}"


def test_a_bracketed_address_keeps_its_colons_in_the_host() -> None:
    assert normal("git@[::1]:owner/work.git") == "network:[::1]/owner/work"
    assert normal("[::1]:owner/work.git") == "network:[::1]/owner/work"
    assert normal("host:a[b]:c") == "network:host/a[b]:c"
    assert normal("https://host") == "network:host/"
