from dataclasses import dataclass
lazy from datetime import datetime
lazy from pathlib import Path

lazy from home.core.refusal import Refused
lazy from home.shell.github.client import Host


@dataclass(frozen=True, slots=True)
class Sources:
    home: Path
    root: Path | None
    host: Host | Refused
    now: datetime
