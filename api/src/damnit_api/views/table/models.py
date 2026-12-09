from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

LAYOUT_VERSION = 1
MAX_NAMES = 1_000

# Glide's default minColumnWidth and maxColumnWidth: the table sets neither,
# so the grid never draws a width outside them.
ColumnWidth = Annotated[float, Field(ge=50, le=500)]
# SQLite's json_patch ends a key at a NUL, so "energy\0" would change "energy".
Name = Annotated[
    str, StringConstraints(min_length=1, max_length=256, pattern=r"^[^\x00]*$")
]
# An empty map merges as no change, so a map holds at least one name.
type NameMap[V] = Annotated[dict[Name, V], Field(min_length=1, max_length=MAX_NAMES)]


class LayoutPatch(BaseModel):
    """A JSON merge patch of a view's layout, keyed as the frontend's table state.

    A null removes its key, so the table draws that part from its built-in layout.
    """

    column_visibility: NameMap[bool | None] | None = None
    column_order: list[Name] | None = Field(default=None, max_length=MAX_NAMES)
    column_sizing: NameMap[ColumnWidth | None] | None = None
    # Not a list, which a merge patch replaces whole, so one tag can change alone.
    checked_tags: NameMap[Literal[True] | None] | None = None

    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", strict=True)

    @field_validator("column_order")
    @classmethod
    def _names_once(cls, order: list[str] | None) -> list[str] | None:
        if order is not None and len(set(order)) < len(order):
            msg = "A column order names each column once"
            raise ValueError(msg)

        return order

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if not self.model_fields_set:
            msg = "A layout patch changes at least one part of the layout"
            raise ValueError(msg)

        return self

    def to_dict(self) -> dict:
        return self.model_dump(by_alias=True, exclude_unset=True)
