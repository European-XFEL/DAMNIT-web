"""The tables of `proposals.sqlite`."""

from datetime import UTC, datetime

from damnit_web_core.types import ProposalCycle, ProposalNumber
from pydantic import computed_field
from sqlalchemy import Column
from sqlalchemy.types import TypeDecorator
from sqlmodel import JSON, DateTime, Field, SQLModel, func


class UtcDateTime(TypeDecorator):
    """A time stored in UTC, read back with its zone, which SQLite drops.

    Storing a time with no zone raises a `TypeError`.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None

        if value.tzinfo is None:
            # `astimezone` would take it as the host's local time
            msg = f"The time {value} has no time zone"
            raise TypeError(msg)

        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None

        return value.replace(tzinfo=UTC)


class _CreatedAtMixin:
    created_at: datetime = Field(
        default=None,
        sa_column=Column(DateTime(timezone=False), server_default=func.now()),
    )


class _UpdatedAtMixin:
    updated_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=False), onupdate=func.now())
    )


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


class ProposalMeta(ProposalMetaBase, _CreatedAtMixin, _UpdatedAtMixin, table=True): ...
