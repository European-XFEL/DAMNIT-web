"""Read a proposal's details from MyMdC.

Copied from the API's `metadata/services.py`, whose copy goes once the API reads
every proposal from `proposals.sqlite`.
"""

from datetime import UTC, datetime
from pathlib import Path

from anyio import Path as APath
from damnit_web.core.paths import DAMNIT_PATH
from damnit_web.core.types import ProposalNumber
from damnit_web.databases.proposals.models import ProposalMetaBase
from damnit_web.mymdc.clients import MyMdCClient
from structlog import get_logger

logger = get_logger()

# MyMdC gives every proposal's path under it, whatever the data root.
DEFAULT_DATA_ROOT = Path("/gpfs/exfel/exp")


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
    """Get proposal metadata by proposal number, using the provided MyMdC Client."""
    proposal = await client.get_proposal_by_number(proposal_number)
    cycle = await client.get_cycle_by_id(proposal.instrument_cycle_id)
    path = _proposal_folder(proposal_number, proposal.def_proposal_path, data_root)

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
