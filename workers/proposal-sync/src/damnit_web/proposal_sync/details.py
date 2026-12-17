"""Read a proposal's details from MyMdC.

Adapted from the API's `metadata/services.py`, whose version goes once the API
reads every proposal from `proposals.sqlite`.
"""

from datetime import datetime
from pathlib import Path

import httpx
from damnit_web.core.paths import DEFAULT_DATA_ROOT
from damnit_web.core.types import ProposalNumber
from damnit_web.databases.proposals.models import ProposalMetaBase, utc_now
from damnit_web.mymdc.clients import MyMdCClient
from structlog import get_logger

logger = get_logger()


def _proposal_folder(
    proposal_number: ProposalNumber, def_proposal_path: str, data_root: Path
) -> Path:
    """The proposal's folder on GPFS, from MyMdC's `def_proposal_path`."""
    if not def_proposal_path:
        msg = f"MyMdC has no path for proposal {proposal_number}"
        raise ValueError(msg)

    # Most often the raw path, `/gpfs/exfel/exp/SCS/202131/p900212/raw`, but
    # sometimes the proposal folder itself, `/gpfs/exfel/exp/XMPL/202550/p700005`
    path = Path(def_proposal_path)

    if path.parts[-1] == "raw":
        path = path.parent
    elif "/d/raw/" in str(path):
        # e.g. `/gpfs/exfel/d/raw/XMPL/202550/p700005`
        path = Path(str(path).replace("/d/raw/", "/exp/"))
    elif not path.parts[-1].startswith("p"):
        msg = f"Unexpected proposal path format: {path!s}"
        raise ValueError(msg)

    return _under_data_root(path, data_root)


def _under_data_root(path: Path, data_root: Path) -> Path:
    """Move a path under `/gpfs/exfel/exp` to the same place under the data root.

    A path elsewhere comes back unchanged."""
    if not path.is_relative_to(DEFAULT_DATA_ROOT):
        return path

    return data_root / path.relative_to(DEFAULT_DATA_ROOT)


async def fetch_proposal_meta(
    client: MyMdCClient, proposal_number: ProposalNumber, data_root: Path
) -> ProposalMetaBase:
    """The details MyMdC gives. The DAMNIT folder and the proposal folder's mode stay
    at their defaults, for the caller to fill in.
    """
    proposal = await client.get_proposal_by_number(proposal_number)
    cycle = await client.get_cycle_by_id(proposal.instrument_cycle_id)
    path = _proposal_folder(proposal_number, proposal.def_proposal_path, data_root)

    start_date = proposal.beamtime_start_at or proposal.begin_at
    end_date = proposal.beamtime_end_at or proposal.end_at

    await logger.ainfo("Proposal metadata", path=path)

    principal_investigator = await _fetch_user_name(
        client, proposal.principal_investigator_id
    )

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
        damnit_path=None,
        embargo_ends_at=(
            datetime.fromisoformat(proposal.release_at) if proposal.release_at else None
        ),
        open_data=bool(proposal.flg_public),
        details_read_at=utc_now(),
    )


async def _fetch_user_name(client: MyMdCClient, user_id: int) -> str | None:
    """The user's name, or None for a user MyMdC deleted, such as a proposal's PI."""
    try:
        user = await client.get_user_by_id(user_id)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == httpx.codes.NOT_FOUND:
            return None
        raise

    return user.name
