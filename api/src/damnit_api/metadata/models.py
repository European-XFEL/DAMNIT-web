"""Metadata models."""

from datetime import datetime

from damnit_web_core.types import ProposalCycle, ProposalNumber
from pydantic import computed_field
from sqlmodel import JSON, Column, Field, SQLModel

from .. import get_logger
from .._db.models import CreatedAtMixin, UpdatedAtMixin, UtcDateTime

logger = get_logger()


def semester_of(start_date: datetime | None) -> str | None:
    """`YYYY01` for a start before July, `YYYY02` from July."""
    if start_date is None:
        return None

    return f"{start_date.year}{'01' if start_date.month < 7 else '02'}"


class ProposalMetaBase(SQLModel):
    """Proposal Metadata."""

    id: int = Field(default=None, primary_key=True)
    number: ProposalNumber
    cycle: ProposalCycle
    instrument: str
    path: str
    title: str
    principal_investigator: str
    start_date: datetime | None
    end_date: datetime | None

    damnit_path: str | None
    damnit_paths_searched: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON),
    )

    proposal_read_only: bool = False
    damnit_path_last_check: datetime | None = Field(default=None, sa_type=UtcDateTime)

    embargo_ends_at: datetime | None = Field(default=None, sa_type=UtcDateTime)
    open_data: bool = False
    details_read_at: datetime | None = Field(default=None, sa_type=UtcDateTime)

    @computed_field
    def semester(self) -> str | None:
        return semester_of(self.start_date)


class ProposalMeta(ProposalMetaBase, CreatedAtMixin, UpdatedAtMixin, table=True): ...
