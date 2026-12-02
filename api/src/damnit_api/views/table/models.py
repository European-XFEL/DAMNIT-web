from typing import Literal

from pydantic import BaseModel, ConfigDict, PositiveFloat
from pydantic.alias_generators import to_camel

LAYOUT_VERSION = 1


class LayoutPatch(BaseModel):
    """A JSON merge patch of a view's layout, keyed as the frontend's table state.

    A null removes its key, so the table draws that part from its built-in layout.
    """

    column_visibility: dict[str, bool | None] | None = None
    column_order: list[str] | None = None
    column_sizing: dict[str, PositiveFloat | None] | None = None
    # The tags whose columns the table shows, each true; a null unchecks one.
    checked_tags: dict[str, Literal[True] | None] | None = None

    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", strict=True)

    def to_dict(self) -> dict:
        return self.model_dump(by_alias=True, exclude_unset=True)
