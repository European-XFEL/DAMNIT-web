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

    def key(self):
        """The run's (proposal, run) pair, as DAMNIT's tables store it."""
        # Those tables declare no column types, so a proposal sent as text
        # would match none of the integers stored in them. `int` also keeps
        # a string such as "../.." out of a guest run's preview file name.
        return (int(self.proposal), self.run)
