"""GraphQL router for metadata."""

from __future__ import annotations

from typing import TYPE_CHECKING

import strawberry
import strawberry.experimental.pydantic as st_pydantic
from damnit_web.databases.proposals import models

from .. import get_logger
from ..auth.permissions import IsAuthenticated
from . import services

if TYPE_CHECKING:
    from ..shared.gql import Context

logger = get_logger()


@st_pydantic.type(model=models.ProposalMetaBase, all_fields=True, include_computed=True)
class ProposalMeta:
    """Proposal metadata."""


@strawberry.type
class Query:
    @strawberry.field(permission_classes=[IsAuthenticated])
    async def read_only_for_user(
        self, info: strawberry.Info[Context], proposal_number: int
    ) -> bool | None:
        """Whether the user may not write to the proposal, or null when MyMdC fails.

        A query of its own, not a `ProposalMeta` field, so a proposal list never sends
        two uncached MyMdC reads per proposal.
        """
        # The OAuth login needs no MyMdC read, unlike `get_user`
        login = info.context.oauth_user.preferred_username
        try:
            writer = await services.is_proposal_writer(
                info.context.mymdc, proposal_number, login
            )
        except Exception:
            # Do not respond with upstream errors directly, as in the permission check
            await logger.aexception(
                "Could not check write access", proposal=proposal_number
            )
            return None

        return not writer

    @strawberry.field(permission_classes=[IsAuthenticated])
    async def proposal_metadata(
        self,
        info: strawberry.Info[Context],
        proposal_numbers: list[int],
    ) -> list[ProposalMeta] | None:
        """Fetch metadata for the given proposal numbers.

        !!! warning

            Proposals not accessible to the user are silently dropped from the result
            rather than raising an error.
        """
        from ..shared.settings import settings

        if info.context.request is None:
            return None

        if settings.is_local:
            return [
                ProposalMeta.from_pydantic(services._local_proposal_meta(n))
                for n in proposal_numbers
            ]

        mymdc, session = info.context.mymdc, info.context.session

        user = await info.context.get_user()
        allowed_proposal_numbers = [n for n in proposal_numbers if n in user.proposals]
        if dropped := set(proposal_numbers) - set(allowed_proposal_numbers):
            await logger.ainfo(
                "Dropping proposals not accessible to the user",
                proposals=sorted(dropped),
                user=user.preferred_username,
            )

        proposals_meta = await services._get_proposal_meta_many(
            mymdc,
            allowed_proposal_numbers,
            session,
        )

        return [
            ProposalMeta.from_pydantic(models.ProposalMetaBase.model_validate(p))
            for p in proposals_meta
        ]
