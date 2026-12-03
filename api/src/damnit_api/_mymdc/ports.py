"""MyMdC Ports (Interfaces) definitions."""

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

import async_lru

from .. import get_logger
from .models import (
    InstrumentCycle,
    Proposal,
    ProposalNumber,
    User,
    UserId,
    UserProposals,
)

if TYPE_CHECKING:
    from . import clients

logger = get_logger()


class MyMdCPort(ABC):
    """MyMdC Port Definition.

    Each `get_*` read caches its result for an hour per argument. The proposal
    and a user's proposal list also have a `fetch_*` read, which asks MyMdC on
    every call. The write check reads both with `fetch_*`, so a user removed from
    a proposal or its team is refused at the next write.

    !!! todo

        Remove the async_lru caching after hishel MR merged and repository
        added for main metadata module. Keep `fetch_proposal_by_number` and
        `fetch_user_proposals` uncached then, since the write check relies on them.
    """

    @classmethod
    def from_global(cls) -> "clients.MyMdCClient":
        """Create a MyMdCPort from the global client."""
        from damnit_api import _mymdc

        if _mymdc.CLIENT is None:
            msg = "MyMdC client has not been initialized. Call bootstrap() first."
            raise RuntimeError(msg)
        return _mymdc.CLIENT

    @abstractmethod
    async def _get_proposal_by_number(self, number: ProposalNumber) -> dict: ...

    @async_lru.alru_cache(ttl=60 * 60)  # TODO: remove
    async def get_proposal_by_number(self, number: ProposalNumber) -> Proposal:
        """Get a proposal by its number, cached for an hour."""
        return await self.fetch_proposal_by_number(number)

    async def fetch_proposal_by_number(self, number: ProposalNumber) -> Proposal:
        """Get a proposal by its number, asking MyMdC on every call."""
        return Proposal.model_validate(await self._get_proposal_by_number(number))

    @abstractmethod
    async def _get_user_by_id(self, id: UserId) -> dict: ...

    @async_lru.alru_cache(ttl=60 * 60)  # TODO: remove
    async def get_user_by_id(self, id: UserId) -> User:
        """Get a user by their (MyMdC) ID, cached for an hour."""
        return User.model_validate(await self._get_user_by_id(id))

    @abstractmethod
    async def _get_cycle_by_id(self, id: int) -> dict: ...

    @async_lru.alru_cache(ttl=60 * 60)  # TODO: remove
    async def get_cycle_by_id(self, id: int) -> InstrumentCycle:
        """Get an instrument cycle by its ID, cached for an hour."""
        return InstrumentCycle.model_validate(await self._get_cycle_by_id(id))

    @abstractmethod
    async def _get_user_proposals(self, id: UserId) -> dict: ...

    @async_lru.alru_cache(ttl=60 * 60)  # TODO: remove
    async def get_user_proposals(self, id: UserId) -> UserProposals:
        """Get all proposals associated with a user ID, cached for an hour."""
        return await self.fetch_user_proposals(id)

    async def fetch_user_proposals(self, id: UserId) -> UserProposals:
        """Get all proposals associated with a user ID, asking MyMdC on every call."""
        return UserProposals.model_validate(await self._get_user_proposals(id))
