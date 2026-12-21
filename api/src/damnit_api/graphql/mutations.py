import strawberry
from strawberry.types import Info

from .. import get_logger
from ..auth.permissions import PROPOSAL_WRITE_PERMISSIONS, SentOverHTTP
from ..runs.services import is_editable, save_comment, save_variable
from ..runs.types import Any
from ..shared.errors import ForbiddenError
from .inputs import DatabaseInput, RunIdInput
from .queries import _ensure_damnit_path

logger = get_logger()


@strawberry.type
class SaveResult:
    saved: bool
    # When not saved, the newer value that changed since the edit began.
    current: Any | None = None


@strawberry.type
class Mutation:
    @strawberry.mutation(permission_classes=[SentOverHTTP, *PROPOSAL_WRITE_PERMISSIONS])
    async def save_comment(
        self,
        info: Info,
        database: DatabaseInput,
        run: RunIdInput,
        text: str,
        previous: str | None = None,
    ) -> SaveResult:
        """Save a run's comment, unless it changed from `previous` meanwhile."""
        await _check_editable(info, database.proposal)
        conflict = await save_comment(
            database.proposal, _run_id(run), text, previous=previous
        )
        if conflict is None:
            await _log_saved(info, run, "comment")

        return _result(conflict)

    @strawberry.mutation(permission_classes=[SentOverHTTP, *PROPOSAL_WRITE_PERMISSIONS])
    async def save_variable(
        self,
        info: Info,
        database: DatabaseInput,
        run: RunIdInput,
        name: str,
        text: str | None = None,
        previous: Any | None = None,
    ) -> SaveResult:
        """Save a user variable from its typed text, as `save_comment` does.

        An empty or null `text` clears the value.
        """
        await _check_editable(info, database.proposal)
        conflict = await save_variable(
            database.proposal, _run_id(run), name, text, previous=previous
        )
        if conflict is None:
            await _log_saved(info, run, name)

        return _result(conflict)


async def _check_editable(info, proposal):
    await _ensure_damnit_path(info, proposal)
    if not await is_editable(proposal):
        msg = "This proposal cannot be edited here."
        raise ForbiddenError(msg)


def _run_id(run):
    # DAMNIT's tables declare no column types, so a proposal sent as text would
    # match none of the integers stored in them.
    return (int(run.proposal), run.run)


async def _log_saved(info, run, name):
    # DAMNIT stores no author, and the web saves every value as one account.
    await logger.ainfo(
        "Saved run value",
        proposal=int(run.proposal),
        run=run.run,
        name=name,
        user=info.context.oauth_user.preferred_username,
    )


def _result(conflict):
    if conflict is None:
        return SaveResult(saved=True)

    return SaveResult(saved=False, current=Any(conflict.stored))
