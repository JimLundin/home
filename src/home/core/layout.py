HOME_FILE = "home.toml"

PROJECTS = "projects"


def project(key: str) -> str:
    return f"{HOME_FILE} [{PROJECTS}.{key}]"
