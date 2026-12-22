import strawberry
from damnit_web.damnit.writer import Saved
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
    # The value stored now, as a read sends it: the one saved, or else the newer
    # value that changed since the edit began.
    current: Any | None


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
        run_id = run.key()
        result = await save_comment(database.proposal, run_id, text, previous=previous)

        return await _respond(info, run_id, "comment", result)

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
        run_id = run.key()
        result = await save_variable(
            database.proposal, run_id, name, text, previous=previous
        )

        return await _respond(info, run_id, name, result)


async def _check_editable(info, proposal):
    await _ensure_damnit_path(info, proposal)
    if not await is_editable(proposal):
        msg = "This proposal cannot be edited here."
        raise ForbiddenError(msg)


async def _log_saved(info, run_id, name):
    # DAMNIT stores no author, and the web saves every value as one account.
    proposal, run = run_id
    await logger.ainfo(
        "Saved run value",
        proposal=proposal,
        run=run,
        name=name,
        user=info.context.oauth_user.preferred_username,
    )


async def _respond(info, run_id, name, result):
    saved = isinstance(result, Saved)
    if saved:
        await _log_saved(info, run_id, name)

    return SaveResult(saved=saved, current=Any(result.stored))
