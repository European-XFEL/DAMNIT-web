"""Metadata routers."""

from damnit_web_core.types import ProposalNumber
from damnit_web_databases.proposals.models import ProposalMeta
from fastapi import APIRouter

from .._db.dependencies import DBSession
from .._mymdc.dependencies import MyMdCClient
from ..auth.dependencies import User
from . import services

router = APIRouter(prefix="/metadata", tags=["metadata"])


@router.get("/proposal/{proposal_number}")
async def get_proposal_meta(
    proposal_number: ProposalNumber, mymdc: MyMdCClient, user: User, session: DBSession
) -> ProposalMeta:
    """Get proposal metadata by proposal number."""
    return await services.get_proposal_meta(mymdc, proposal_number, user, session)
