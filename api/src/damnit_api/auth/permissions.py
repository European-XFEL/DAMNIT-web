"""Strawberry permissions for GraphQL authorization."""

from damnit_web.core.types import proposal_number
from starlette.websockets import WebSocket
from strawberry.exceptions import StrawberryGraphQLError
from strawberry.permission import BasePermission
from strawberry.types import Info

from .. import get_logger
from ..metadata.services import check_user_may_view, check_user_may_write
from ..shared.errors import ForbiddenError, UnauthenticatedError

logger = get_logger()


class IsAuthenticated(BasePermission):
    message = "Authentication required."
    error_extensions = {"code": UnauthenticatedError.code}  # ruff: ignore[mutable-class-default]  # Strawberry reads it per class

    async def has_permission(self, source, info: Info, **kwargs) -> bool:
        return info.context is not None and info.context.oauth_user is not None


class SentOverHTTP(BasePermission):
    message = "Send a change over HTTP, not over live updates."
    error_extensions = {"code": ForbiddenError.code}  # ruff: ignore[mutable-class-default]  # Strawberry reads it per class

    async def has_permission(self, source, info: Info, **kwargs) -> bool:
        # The live updates socket checks no Origin, so a page on a sibling host
        # could send a change with a writer's session cookie.
        return not isinstance(info.context.request, WebSocket)


class IsProposalViewer(BasePermission):
    message = "Access to this proposal is forbidden."
    error_extensions = {"code": ForbiddenError.code}  # ruff: ignore[mutable-class-default]  # Strawberry reads it per class

    async def has_permission(self, source, info: Info, **kwargs) -> bool:
        if "database" not in kwargs:
            # Permission check on a field without a database doesn't make sense, so
            # raise a specific error for these cases
            await logger.aerror(
                "Proposal permission applied to a field without a `database` argument",
                permission=type(self).__name__,
                field=getattr(info, "field_name", None),
            )
            msg = "Field is misconfigured for proposal authorization."
            raise StrawberryGraphQLError(msg)

        proposal_str = getattr(kwargs["database"], "proposal", None)
        if not proposal_str:
            return False

        try:
            proposal = proposal_number(proposal_str)
        except (ValueError, TypeError):
            await logger.ainfo("Invalid proposal identifier", proposal=proposal_str)
            # NOTE: Strawberry shares one permission instance across all requests, so a
            # per-call message must be raised, not stored on `self`.
            msg = "Invalid proposal identifier."
            raise StrawberryGraphQLError(msg) from None

        try:
            user = await info.context.get_user()
            await self._check_user(proposal, user, info.context.mymdc)
        except ForbiddenError:
            return False
        except Exception as exc:
            # Do not respond with upstream errors directly, might contain internal
            # info that shouldn't be sent to client.
            msg = "Could not verify proposal access"
            await logger.aexception(msg, proposal=proposal_str)
            raise StrawberryGraphQLError(msg) from exc

        return True

    async def _check_user(self, proposal, user, client):
        await check_user_may_view(proposal, user)


class IsProposalWriter(IsProposalViewer):
    message = "Writing to this proposal is forbidden."

    async def _check_user(self, proposal, user, client):
        await check_user_may_write(client, proposal, user)


PROPOSAL_VIEW_PERMISSIONS = [IsAuthenticated, IsProposalViewer]
PROPOSAL_WRITE_PERMISSIONS = [IsAuthenticated, IsProposalWriter]
