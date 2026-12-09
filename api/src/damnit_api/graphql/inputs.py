"""Input types that more than one slice's fields take."""

import strawberry

from ..shared.const import DEFAULT_PROPOSAL


@strawberry.input
class DatabaseInput:
    proposal: str | None = strawberry.field(default=DEFAULT_PROPOSAL)
    path: str | None = strawberry.field(default=strawberry.UNSET)


@strawberry.input
class RunIdInput:
    proposal: str
    run: int
