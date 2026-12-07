from collections.abc import AsyncGenerator
from contextlib import aclosing
from enum import Enum

import strawberry
import strawberry.experimental.pydantic as st_pydantic
from graphql import GraphQLError
from strawberry.scalars import JSON
from strawberry.types import Info

from ..auth.permissions import PROPOSAL_VIEW_PERMISSIONS, proposal_number
from ..graphql.inputs import DatabaseInput
from ..shared.errors import InvalidInputError
from . import models, services


@strawberry.enum
class ViewKind(Enum):
    TABLE = "table"


# Strawberry maps no bare dict, so the JSON documents are typed by hand.
@st_pydantic.type(model=models.View, all_fields=True)
class View:
    layout: JSON


@st_pydantic.type(model=models.Change, all_fields=True, name="ViewChange")
class ViewChange:
    patch: JSON
    before: JSON


def _proposal_number(database: DatabaseInput) -> int:
    # IsProposalViewer has already refused a proposal that does not parse.
    return proposal_number(str(database.proposal))


@strawberry.type
class Query:
    @strawberry.field(permission_classes=PROPOSAL_VIEW_PERMISSIONS)
    async def default_view(
        self, info: Info, database: DatabaseInput, kind: ViewKind
    ) -> View:
        saved = await services.read_default_view(
            info.context.views_db, _proposal_number(database), kind.value
        )

        return View.from_pydantic(saved)


@strawberry.type
class Subscription:
    @strawberry.subscription(permission_classes=PROPOSAL_VIEW_PERMISSIONS)
    async def default_view_changes(
        self, info: Info, database: DatabaseInput, kind: ViewKind, after: int
    ) -> AsyncGenerator[list[ViewChange]]:
        changes = services.watch_default_view_changes(
            info.context.views_db,
            _proposal_number(database),
            kind.value,
            after,
        )
        async with aclosing(changes):
            try:
                async for batch in changes:
                    yield [ViewChange.from_pydantic(change) for change in batch]
            except InvalidInputError as exc:
                raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
