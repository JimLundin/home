from ordered import FrozenList

HOME_FILE = "home.toml"

PROJECTS = "projects"

RETIRED: FrozenList[str] = FrozenList(("docs/agents/flow.toml", "projects/"))


def retired(path: str) -> str:
    return f"{path}: retired by {HOME_FILE}; move what it holds into {HOME_FILE}, then delete it"


def project(key: str) -> str:
    return f"{HOME_FILE} [{PROJECTS}.{key}]"
