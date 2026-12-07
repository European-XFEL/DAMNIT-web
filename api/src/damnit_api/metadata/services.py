"""Metadata services."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import httpx
from anyio import Path as APath
from damnit_web_core.types import ProposalNumber
from sqlalchemy import func
from sqlalchemy.dialects.sqlite import insert
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from .. import get_logger
from ..runs.sqlite import DAMNIT_PATH
from ..shared.errors import ForbiddenError
from .models import ProposalMeta, ProposalMetaBase

logger = get_logger()

if TYPE_CHECKING:
    from damnit_web_mymdc.clients import MyMdCClient
    from damnit_web_mymdc.models import Proposal

    from .._db.dependencies import DBSession
    from ..auth.dependencies import User


MYMDC_ZONE = ZoneInfo("Europe/Berlin")


def _local_proposal_meta(proposal_number: ProposalNumber) -> ProposalMeta:
    """Synthetic metadata for local/dev mode."""
    from ..shared.settings import settings

    return ProposalMeta(
        id=0,
        number=proposal_number,
        cycle="197001",
        instrument="LOC",
        path=str(settings.damnit_path),
        title=str(settings.damnit_path),
        principal_investigator="Local Development",
        start_date=datetime(1970, 1, 1, tzinfo=UTC),
        end_date=None,
        damnit_path=str(settings.damnit_path),
    )


async def _local_proposal_number() -> int | None:
    from ..runs.sqlite import async_active_proposal
    from ..shared.const import DEFAULT_PROPOSAL

    return await async_active_proposal(DEFAULT_PROPOSAL)


def _proposal_folder(proposal_number: ProposalNumber, def_proposal_path: str) -> Path:
    """The proposal's folder on GPFS, from MyMdC's `def_proposal_path`."""
    if not def_proposal_path:
        msg = f"MyMdC has no path for proposal {proposal_number}"
        raise ValueError(msg)

    # This **should** always be the raw path,
    # e.g. `/gpfs/exfel/exp/SCS/202131/p900212/raw`
    path_raw = Path(def_proposal_path)

    if path_raw.parts[-1] != "raw":
        # Unless it's not
        if "/d/raw/" in str(path_raw):
            # e.g. `/gpfs/exfel/d/raw/XMPL/202550/p700005`
            path_raw = Path(str(path_raw).replace("/d/raw/", "/exp/"))
        elif path_raw.parts[-1].startswith("p"):
            # e.g. `/gpfs/exfel/exp/XMPL/202550/p700005`
            path_raw = path_raw / "raw"
        else:
            msg = f"Unexpected proposal path format: {path_raw!s}"
            # TODO: better exception
            raise ValueError(msg)

    return _under_data_root(path_raw.parent)


async def _fetch_proposal_meta(
    client: "MyMdCClient", proposal_number: ProposalNumber
) -> ProposalMetaBase:
    """Get proposal metadata by proposal number, using the provided MyMdC Client."""
    proposal = await client.get_proposal_by_number(proposal_number)
    cycle = await client.get_cycle_by_id(proposal.instrument_cycle_id)
    path = _proposal_folder(proposal_number, proposal.def_proposal_path)

    try:
        path_read_only = (await APath(path).stat()).st_mode & 0o222 == 0
    except Exception:
        path_read_only = False

    start_date = proposal.beamtime_start_at or proposal.begin_at
    end_date = proposal.beamtime_end_at or proposal.end_at

    await logger.ainfo("Proposal metadata", path=path)

    damnit_path, damnit_paths_searched = await _search_damnit_dir(path)

    await logger.adebug(
        "Damnit path info",
        damnit_path=damnit_path,
        damnit_paths_searched=[str(p) for p in damnit_paths_searched],
    )

    principal_investigator = None
    if proposal.users_info:
        for user in proposal.users_info:
            if user.user_id == proposal.principal_investigator_id:
                principal_investigator = user.name
                break

    if not principal_investigator:
        pi = await client.get_user_by_id(proposal.principal_investigator_id)
        if pi:
            principal_investigator = pi.name

    now = datetime.now(tz=UTC)
    return ProposalMetaBase(
        id=proposal.id,
        number=proposal.number,
        cycle=cycle.identifier,
        instrument=proposal.instrument_identifier,
        path=str(path),
        title=proposal.title,
        principal_investigator=principal_investigator or "Unknown",
        start_date=datetime.fromisoformat(start_date) if start_date else None,
        end_date=datetime.fromisoformat(end_date) if end_date else None,
        damnit_path=str(damnit_path) if damnit_path else None,
        damnit_paths_searched=[str(p) for p in damnit_paths_searched],
        proposal_read_only=path_read_only,
        damnit_path_last_check=now,
        embargo_ends_at=(
            datetime.fromisoformat(proposal.release_at) if proposal.release_at else None
        ),
        open_data=bool(proposal.flg_public),
        details_read_at=now,
    )


def _under_data_root(path: Path) -> Path:
    """Move a path under `/gpfs/exfel/exp` to the same place under the data root.

    A path elsewhere comes back unchanged."""
    from ..shared.settings import DEFAULT_DATA_ROOT, settings

    if not path.is_relative_to(DEFAULT_DATA_ROOT):
        return path

    return settings.data_root / path.relative_to(DEFAULT_DATA_ROOT)


async def _search_damnit_dir(path: Path) -> tuple[Path | None, list[Path]]:
    """Search for the DAMNIT directory of the proposal at `path`.

    Looks in `usr/Shared/amore` only, since runs are opened from there alone: a
    proposal found in `usr/Shared/amore-online` would be listed and then not open."""
    damnit_path = APath(path) / DAMNIT_PATH
    try:
        damnit_path = await damnit_path.resolve()
        if await damnit_path.is_dir():
            return Path(damnit_path), [Path(damnit_path)]
    except PermissionError:
        await logger.awarning(f"Permission denied when accessing {damnit_path}")

    return None, [Path(damnit_path)]


async def check_user_may_view(
    proposal_number: ProposalNumber,
    user: "User",
) -> None:
    """Check if the user may view the given proposal number.

    Raises `ForbiddenError` if not allowed.
    """
    from ..shared.settings import settings

    if settings.is_local:
        return

    if proposal_number not in user.proposals:
        await logger.ainfo(
            "Access refused", proposal=proposal_number, user=user.preferred_username
        )
        msg = (
            f"User not authorized for proposal {proposal_number}, or proposal does not "
            "exist."
        )
        raise ForbiddenError(msg)

    return


async def check_user_may_write(
    client: "MyMdCClient",
    proposal_number: ProposalNumber,
    user: "User",
) -> None:
    """Check if the user may write to the given proposal number.

    Raises `ForbiddenError` if not allowed. A failed MyMdC request raises its own error.
    """
    await check_user_may_view(proposal_number, user)

    if not await is_proposal_writer(client, proposal_number, user.preferred_username):
        await logger.ainfo(
            "Write refused", proposal=proposal_number, user=user.preferred_username
        )
        msg = f"User may not write to proposal {proposal_number}."
        raise ForbiddenError(msg)


async def is_proposal_writer(
    client: "MyMdCClient", proposal_number: ProposalNumber, login: str
) -> bool:
    """Whether the login may write to the proposal.

    Under embargo, anyone the proposal is accessible to may write. Once it is released
    or public, only its team may: a login in its `users_ids`, its PI, its main proposer
    or its local contact. Every outsider is refused. In local mode, anyone may write.

    A failed MyMdC request raises its own error.
    """
    from ..shared.settings import settings

    if settings.is_local:
        return True

    # Both uncached, so a user MyMdC drops from the proposal or its team is refused at
    # the next write. `user.proposals` stays cached for up to an hour.
    accessible, proposal = await asyncio.gather(
        client.fetch_user_proposals(login),
        client.fetch_proposal_by_number(proposal_number),
    )
    if proposal_number not in {p.proposal_number for p in accessible.root}:
        return False

    embargo_ends_at = (
        datetime.fromisoformat(proposal.release_at)
        if proposal.release_at is not None
        else None
    )
    if not _is_released_or_public(embargo_ends_at, open_data=bool(proposal.flg_public)):
        return True

    if login in _team_logins(proposal):
        return True

    # A failed lookup, such as a timeout, decides nothing while another role matches.
    # A 404, such as for a deleted local contact, says that role is not this login.
    results = await asyncio.gather(
        *(
            client.get_user_by_id(user_id)
            for user_id in _team_ids_without_login(proposal)
        ),
        return_exceptions=True,
    )
    if any(
        not isinstance(found, BaseException) and found.uid == login for found in results
    ):
        return True

    for error in results:
        if isinstance(error, BaseException) and not _is_not_found(error):
            raise error

    return False


def _is_released_or_public(embargo_ends_at: datetime | None, open_data: bool) -> bool:
    """A proposal with no `embargo_ends_at` is under embargo unless its data is open."""
    if open_data:
        return True

    if embargo_ends_at is None:
        return False

    return embargo_ends_at <= datetime.now(tz=UTC)


def _is_not_found(error: BaseException) -> bool:
    """Whether MyMdC answered 404, so the user asked for does not exist."""
    return (
        isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 404
    )


def _team_logins(proposal: "Proposal") -> set[str]:
    """The logins in `users_ids`, whose entries are `(user_id, login, provider)`."""
    return {login for _, login, _ in proposal.users_ids or []}


def _team_ids_without_login(proposal: "Proposal") -> set[int]:
    """The ids of the PI, main proposer and local contact when `users_ids` gives no
    login for them."""
    with_login = {user_id for user_id, _, _ in proposal.users_ids or []}
    roles = {
        proposal.principal_investigator_id,
        proposal.main_proposer_id,
        proposal.local_contact_id,
    }

    return {user_id for user_id in roles if user_id is not None} - with_login


async def _get_proposal_meta(
    client: "MyMdCClient",
    proposal_number: ProposalNumber,
    session: "DBSession",
) -> ProposalMeta:
    """Get proposal metadata by proposal number, using the repository and/or provided
    MyMdC Client."""

    statement = select(ProposalMeta).where(ProposalMeta.number == proposal_number)
    result = (await session.exec(statement)).one_or_none()

    if result:
        await logger.ainfo(
            "Loaded proposal metadata from repository", proposal=proposal_number
        )
        return result

    fetched = await _fetch_proposal_meta(client, proposal_number)
    result = await upsert_proposal_meta(session, fetched)
    await session.commit()
    return result


async def upsert_proposal_meta(
    session: AsyncSession, details: ProposalMetaBase
) -> ProposalMeta:
    """Store `details` as its proposal's row, over any row another process stored
    since this one looked. The caller commits."""
    values = details.model_dump(exclude={"semester"})
    statement = (
        insert(ProposalMeta)
        .values(values)
        .on_conflict_do_update(
            index_elements=["id"],
            # An upsert skips the column's onupdate.
            set_={**values, "updated_at": func.now()},
        )
        .returning(ProposalMeta)
    )
    result = await session.exec(
        statement, execution_options={"populate_existing": True}
    )

    return result.scalar_one()


def _chunks(list_, n=10):
    for i in range(0, len(list_), n):
        yield list_[i : i + n]


async def _get_proposal_meta_many(
    client: "MyMdCClient",
    proposal_numbers: list[ProposalNumber],
    session: "DBSession",
    only_with_damnit: bool = True,
    start_after: datetime | None = None,
) -> list[ProposalMeta]:
    statement = select(ProposalMeta).where(
        col(ProposalMeta.number).in_(proposal_numbers)
    )

    filters = []
    if only_with_damnit:
        filters.append(lambda p: p.damnit_path is not None)

    if start_after:
        if start_after.tzinfo:
            # SQLite keeps start_date as MyMdC's local time, with no zone.
            start_after = start_after.astimezone(MYMDC_ZONE).replace(tzinfo=None)
        filters.append(lambda p: p.start_date and p.start_date >= start_after)

    results = list((await session.exec(statement)).all())
    missing = set(proposal_numbers) - {p.number for p in results}

    if not missing:
        return [p for p in results if all(f(p) for f in filters)]

    for chunk in _chunks(list(missing), n=10):
        new_fetched = await asyncio.gather(
            *[_fetch_proposal_meta(client, number) for number in chunk],
            return_exceptions=True,
        )
        results.extend([
            await upsert_proposal_meta(session, details)
            for details in new_fetched
            if not isinstance(details, BaseException)
        ])
        await session.commit()

    return [p for p in results if all(f(p) for f in filters)]


async def get_proposal_meta(
    client: "MyMdCClient",
    proposal_number: ProposalNumber,
    user: "User",
    session: "DBSession",
) -> ProposalMeta:
    """Get proposal metadata by proposal number, using the repository and/or provided
    MyMdC Client."""
    from ..shared.settings import settings

    if settings.is_local:
        return _local_proposal_meta(proposal_number)

    await check_user_may_view(proposal_number, user)

    return await _get_proposal_meta(client, proposal_number, session)


async def _update_proposal_meta(
    client: "MyMdCClient",
    proposal_number: ProposalNumber,
    session: "DBSession",
) -> ProposalMeta:
    fetched = await _fetch_proposal_meta(client, proposal_number)

    # Upsert into DB
    statement = select(ProposalMeta).where(ProposalMeta.number == proposal_number)
    result = (await session.exec(statement)).one_or_none()

    if not result:
        new = ProposalMeta(**fetched.model_dump())
        session.add(new)
        await session.commit()
        return new

    for key, value in fetched.model_dump().items():
        if getattr(result, key) != value:
            setattr(result, key, value)

    await session.commit()
    await session.refresh(result)

    return result


async def update_proposal_meta(
    client: "MyMdCClient",
    proposal_number: ProposalNumber,
    user: "User",
    session: "DBSession",
) -> ProposalMeta:
    """Get proposal metadata by proposal number, using the repository and/or provided
    MyMdC Client."""

    await check_user_may_view(proposal_number, user)

    return await _update_proposal_meta(client, proposal_number, session)


async def update_proposal_meta_many(
    client: "MyMdCClient",
    proposal_numbers: list[ProposalNumber],
    user: "User",
    session: "DBSession",
) -> list[ProposalMeta]:
    """Get proposal metadata by proposal number, using the repository and/or provided
    MyMdC Client."""

    for proposal_number in proposal_numbers:
        await check_user_may_view(proposal_number, user)

    results = []
    for chunk in _chunks(proposal_numbers, n=10):
        new_fetched = await asyncio.gather(
            *[_update_proposal_meta(client, number, session) for number in chunk],
            return_exceptions=True,
        )
        results.extend([p for p in new_fetched if not isinstance(p, BaseException)])

    return results
