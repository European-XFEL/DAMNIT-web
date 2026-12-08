"""The tables of `proposals.sqlite`."""

from datetime import UTC, datetime

from damnit_web.core.types import ProposalCycle
from pydantic import BaseModel, ConfigDict, Field, computed_field
from sqlalchemy import JSON, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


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


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class _AuditColumns:
    """`created_at` and `updated_at` as Advanced Alchemy's `AuditColumns` shapes them,
    so a move onto its bases needs no migration."""

    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, default=utc_now, onupdate=utc_now
    )


def semester_of(start_date: datetime | None) -> str | None:
    """`YYYY01` for a start before July, `YYYY02` from July."""
    if start_date is None:
        return None

    return f"{start_date.year}{'01' if start_date.month < 7 else '02'}"


class ProposalMetaBase(BaseModel):
    """Proposal Metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    # Not ProposalNumber: local mode also serves eight-digit DESY beamtime ids
    number: int = Field(gt=0)
    cycle: ProposalCycle
    instrument: str
    path: str
    title: str
    principal_investigator: str
    start_date: datetime | None
    end_date: datetime | None

    damnit_path: str | None
    damnit_paths_searched: list[str] = Field(default_factory=list)

    proposal_read_only: bool = False
    damnit_path_last_check: datetime | None = None

    embargo_ends_at: datetime | None = None
    open_data: bool = False
    details_read_at: datetime | None = None

    @computed_field
    def semester(self) -> str | None:
        return semester_of(self.start_date)


class ProposalMeta(Base, _AuditColumns):
    __tablename__ = "proposal_meta"

    # MyMdC's proposal id, which the upsert matches on
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    number: Mapped[int]
    cycle: Mapped[str]
    instrument: Mapped[str]
    path: Mapped[str]
    title: Mapped[str]
    principal_investigator: Mapped[str]
    start_date: Mapped[datetime | None]
    end_date: Mapped[datetime | None]

    damnit_path: Mapped[str | None]
    damnit_paths_searched: Mapped[list[str]] = mapped_column(JSON, default=list)

    proposal_read_only: Mapped[bool] = mapped_column(default=False)
    damnit_path_last_check: Mapped[datetime | None] = mapped_column(UtcDateTime)

    embargo_ends_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    open_data: Mapped[bool] = mapped_column(default=False)
    details_read_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class ProposalReadFailure(Base):
    """A proposal whose last read of its details from MyMdC failed.

    A read that succeeds deletes the row, so `failures` counts the failures in a row.
    """

    __tablename__ = "proposal_read_failure"

    number: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    tried_at: Mapped[datetime] = mapped_column(UtcDateTime)
    failures: Mapped[int]
