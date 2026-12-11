"""MyMdC Ports (Interfaces) definitions."""

import asyncio
from abc import ABC, abstractmethod
from typing import Any

import async_lru

from .models import (
    InstrumentCycle,
    Proposal,
    ProposalNumber,
    Run,
    RunType,
    Sample,
    User,
    UserId,
    UserProposals,
)

_PAGE_SIZE = 500
"""MyMdC's largest page."""


class MyMdCWritesOffError(PermissionError):
    """The client's settings do not allow it to change MyMdC."""


class MyMdCPort(ABC):
    """MyMdC Port Definition.

    Each `get_*` read of one entity caches its result for an hour per argument, and
    the run, sample and run type lists ask MyMdC on every call. The proposal
    and a user's proposal list also have a `fetch_*` read, which asks MyMdC on
    every call. The write check reads both with `fetch_*`, so a user removed from
    a proposal or its team is refused at the next write.

    !!! todo

        Remove the async_lru caching after hishel MR merged and repository
        added for main metadata module. Keep `fetch_proposal_by_number` and
        `fetch_user_proposals` uncached then, since the write check relies on them.
    """

    allow_writes: bool
    """Whether the client may change MyMdC, from its settings."""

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

    @abstractmethod
    async def _get_page(self, path: str, params: dict) -> tuple[Any, int]:
        """Read one page of a MyMdC list, and the number of pages the list has."""

    async def _get_all_pages(self, path: str, params: dict) -> list:
        params = {**params, "page_size": _PAGE_SIZE}
        first, page_count = await self._get_page(path, {**params, "page": 1})
        reads = [
            asyncio.create_task(self._get_page(path, {**params, "page": page}))
            for page in range(2, page_count + 1)
        ]
        try:
            rest = await asyncio.gather(*reads)
        except BaseException:
            # gather leaves the other reads running, and each holds a request slot.
            # A TaskGroup cancels them but wraps the HTTP error in an ExceptionGroup
            for read in reads:
                read.cancel()
            await asyncio.gather(*reads, return_exceptions=True)
            raise

        return [first, *(body for body, _ in rest)]

    # The run reads below take no cache: a table load must show what MyMdC holds now.
    async def get_runs(self, number: ProposalNumber) -> list[Run]:
        """Get every run of a proposal, reading the pages after the first at once."""
        pages = await self._get_all_pages(f"proposals/by_number/{number}/runs", {})
        return [Run.model_validate(run) for page in pages for run in page["runs"]]

    async def get_samples(self, proposal_id: int) -> list[Sample]:
        """Get the samples of a proposal, by its MyMdC id."""
        pages = await self._get_all_pages("samples", {"proposal_id": proposal_id})
        return [Sample.model_validate(sample) for page in pages for sample in page]

    async def get_run_types(self, proposal_id: int) -> list[RunType]:
        """Get the run types of a proposal, by its MyMdC id."""
        pages = await self._get_all_pages("experiments", {"proposal_id": proposal_id})
        return [RunType.model_validate(item) for page in pages for item in page]

    @abstractmethod
    async def _put_run(self, run_id: int, body: dict) -> None: ...

    async def save_run_description(self, run_id: int, text: str) -> None:
        """Save a run's description, by its MyMdC id.

        The body holds the description alone, so no stale field of the run is written
        back.

        Raises:
            MyMdCWritesOffError: `allow_writes` is off, checked before any request.
        """
        if not self.allow_writes:
            msg = (
                f"MyMdC writes are off, so run {run_id} was not saved. Turn on "
                "`allow_writes` in the MyMdC settings to allow them."
            )
            raise MyMdCWritesOffError(msg)

        await self._put_run(run_id, {"description": text})
