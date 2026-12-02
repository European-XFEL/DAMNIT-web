from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

LAYOUT_VERSION = 1

ColumnWidth = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class LayoutPatch(BaseModel):
    """A JSON merge patch of a view's layout, keyed as the frontend's table state.

    A null removes its key, so the table draws that part from its built-in layout.
    """

    column_visibility: dict[str, bool | None] | None = None
    column_order: list[str] | None = None
    column_sizing: dict[str, ColumnWidth | None] | None = None
    # Not a list, which a merge patch replaces whole, so one tag can change alone.
    checked_tags: dict[str, Literal[True] | None] | None = None

    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", strict=True)

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if not self.model_fields_set:
            msg = "A layout patch changes at least one part of the layout"
            raise ValueError(msg)

        return self

    def to_dict(self) -> dict:
        return self.model_dump(by_alias=True, exclude_unset=True)
