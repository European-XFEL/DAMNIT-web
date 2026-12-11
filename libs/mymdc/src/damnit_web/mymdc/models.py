"""MyMdC models, re-exported from vendor models and the core types."""

from datetime import datetime

from damnit_web.core.types import ProposalNumber
from pydantic import BaseModel, ConfigDict, Field

from .vendor import GetProposals, InstrumentCycles, Users, UsersProposal, UsersProposals

User = Users
"""MyMdC User model."""

UserId = str
"""MyMdC User ID."""

Proposal = GetProposals
"""MyMdC Proposal model."""

InstrumentCycle = InstrumentCycles
"""MyMdC Instrument Cycle model."""

UserProposal = UsersProposal
"""MyMdC User Proposal model, element returned by `users/{id}/proposals` call."""

UserProposals = UsersProposals
"""MyMdC Users Proposals model, returned by `users/{id}/proposals` call."""


# Written by hand with only the fields read: the generated run model carries about
# 30 fields per run, and a proposal can list thousands of runs.
class Run(BaseModel):
    """A run in `proposals/by_number/{number}/runs`."""

    model_config = ConfigDict(validate_by_name=True)

    id: int
    run_number: int
    description: str | None = None
    sample_id: int | None = None
    run_type_id: int | None = Field(default=None, validation_alias="experiment_id")
    updated_at: datetime


class Sample(BaseModel):
    """A sample in `samples?proposal_id={id}`."""

    id: int
    name: str


class RunType(BaseModel):
    """A run type in `experiments?proposal_id={id}`: MyMdC calls it an experiment."""

    id: int
    name: str


__all__ = [
    "InstrumentCycle",
    "Proposal",
    "ProposalNumber",
    "Run",
    "RunType",
    "Sample",
    "User",
    "UserId",
    "UserProposals",
]
