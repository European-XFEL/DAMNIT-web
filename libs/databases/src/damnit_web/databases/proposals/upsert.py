"""The write of a proposal's details that the API and the proposal sync share."""

from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .models import ProposalMeta, ProposalMetaBase, utc_now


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
            set_={**values, "updated_at": utc_now()},
        )
        .returning(ProposalMeta)
    )
    result = await session.scalars(
        statement, execution_options={"populate_existing": True}
    )

    return result.one()
