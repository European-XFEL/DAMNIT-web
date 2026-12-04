from datetime import UTC, datetime

from sqlalchemy import Column
from sqlalchemy.types import TypeDecorator
from sqlmodel import DateTime, Field, func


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


class CreatedAtMixin:
    created_at: datetime = Field(
        default=None,
        sa_column=Column(DateTime(timezone=False), server_default=func.now()),
    )


class UpdatedAtMixin:
    updated_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=False), onupdate=func.now())
    )
