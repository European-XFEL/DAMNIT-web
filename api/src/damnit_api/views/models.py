from pydantic import BaseModel


class Editor(BaseModel):
    username: str
    name: str


class View(BaseModel):
    layout: dict
    last_change_id: int


class Change(BaseModel):
    id: int
    patch: dict
    before: dict
    tab_id: str | None
