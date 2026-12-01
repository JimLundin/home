import re

PATH_START = re.compile(r"[/?#]")

PATH_END = re.compile(r"[?#]")


def _without_user(login: str) -> str:
    _, _, host = login.rpartition("@")
    return host


def _authority(address: str) -> tuple[str, str]:
    found = PATH_START.search(address)
    cut = found.start() if found is not None else len(address)
    return _without_user(address[:cut]), address[cut:]


def _public_path(path: str) -> str:
    public, *_ = PATH_END.split(path, maxsplit=1)
    return public


def _bracketed(remote: str) -> int:
    opened = remote.find("[")
    after_user = opened > 0 and remote[opened - 1 : opened] == "@"
    if opened != 0 and not after_user:
        return 0
    return remote.find("]", opened) + 1


def _scp(remote: str) -> tuple[str, str] | None:
    separator = remote.find(":", _bracketed(remote))
    login, path = remote[: max(separator, 0)], remote[separator + 1 :]
    drive = len(login) == 1 and path.startswith(("/", "\\"))
    if not login or "/" in login or "\\" in login or drive:
        return None
    return _without_user(login), path


def _network(remote: str) -> tuple[str, str] | None:
    scheme, found, address = remote.partition("://")
    if not found:
        return _scp(remote)
    if scheme.lower() == "file":
        return None
    host, path = _authority(address)
    return host, _public_path(path)


def normal(remote: str) -> str:
    network = _network(remote)
    if network is None:
        return f"local:{remote}"
    host, path = network
    repository = path.strip("/").removesuffix(".git")
    return f"network:{host.lower()}/{repository}"
