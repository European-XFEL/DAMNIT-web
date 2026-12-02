from dataclasses import dataclass


@dataclass(frozen=True)
class Editor:
    username: str
    name: str


@dataclass(frozen=True)
class View:
    layout: dict
    last_change_id: int


@dataclass(frozen=True)
class Change:
    id: int
    patch: dict
    before: dict
    tab_id: str | None
