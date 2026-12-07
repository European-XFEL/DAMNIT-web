from collections.abc import AsyncGenerator
from contextlib import aclosing
from enum import Enum

import strawberry
import strawberry.experimental.pydantic as st_pydantic
from graphql import GraphQLError
from pydantic import ValidationError
from pydantic_core import ErrorDetails
from sqlalchemy.exc import IntegrityError
from starlette.websockets import WebSocket
from strawberry.permission import BasePermission
from strawberry.scalars import JSON
from strawberry.types import Info

from ..auth.permissions import (
    PROPOSAL_VIEW_PERMISSIONS,
    PROPOSAL_WRITE_PERMISSIONS,
    IsAuthenticated,
)
from ..graphql.inputs import DatabaseInput
from ..shared.errors import ForbiddenError, InvalidInputError
from ..shared.models import proposal_number
from . import models, services
from .table.models import LayoutPatch


@strawberry.enum
class ViewKind(Enum):
    TABLE = "table"


_LAYOUT_PATCHES = {ViewKind.TABLE: LayoutPatch}
# Each change stores both ids, and every subscriber gets the tab id.
_MAX_ID_LENGTH = 64


class _SentOverHTTP(BasePermission):
    message = "Send a change to a saved view over HTTP, not over live updates."
    error_extensions = {"code": ForbiddenError.code}  # noqa: RUF012  # Strawberry reads it per class

    async def has_permission(self, source, info: Info, **kwargs) -> bool:
        # The live updates socket checks no Origin, so a page on a sibling host
        # could send a change with a writer's session cookie.
        return not isinstance(info.context.request, WebSocket)


class _ViewsWritable(BasePermission):
    message = "Saved views are read-only on this server."
    error_extensions = {"code": ForbiddenError.code}  # noqa: RUF012  # Strawberry reads it per class

    async def has_permission(self, source, info: Info, **kwargs) -> bool:
        return not info.context.views_read_only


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


def _editor(info: Info) -> models.Editor:
    user = info.context.oauth_user
    return models.Editor(username=user.preferred_username, name=user.name)


def _reason(error: ErrorDetails) -> str:
    # A rule on the whole patch, such as one that changes nothing, has no loc.
    place = ".".join(map(str, error["loc"]))
    return f"{place}: {error['msg']}" if place else error["msg"]


def _validated_patch(kind: ViewKind, patch: JSON) -> dict:
    try:
        model = _LAYOUT_PATCHES[kind].model_validate(patch)
    except ValidationError as exc:
        reasons = "; ".join(
            map(_reason, exc.errors(include_url=False, include_input=False))
        )
        msg = f"Not a change to a {kind.value} view: {reasons}"
        raise InvalidInputError(msg) from exc

    return model.to_dict()


def _checked_id(name: str, value: str) -> str:
    if not 0 < len(value) <= _MAX_ID_LENGTH:
        msg = f"A {name} is 1 to {_MAX_ID_LENGTH} characters, not {len(value)}"
        raise InvalidInputError(msg)

    return value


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

    @strawberry.field(permission_classes=[IsAuthenticated])
    async def views_read_only(self, info: Info) -> bool:
        """Whether this server refuses every change to a saved view."""
        return info.context.views_read_only


@strawberry.type
class Mutation:
    # Ahead of the write check, so a refusal here never reads MyMdC.
    @strawberry.mutation(
        permission_classes=[_SentOverHTTP, _ViewsWritable, *PROPOSAL_WRITE_PERMISSIONS]
    )
    async def change_default_view(
        self,
        info: Info,
        database: DatabaseInput,
        kind: ViewKind,
        patch: JSON,
        tab_id: str,
        idempotency_key: str,
    ) -> View:
        try:
            saved = await services.change_default_view(
                info.context.views_db,
                _proposal_number(database),
                kind.value,
                _validated_patch(kind, patch),
                _editor(info),
                tab_id=_checked_id("tab_id", tab_id),
                idempotency_key=_checked_id("idempotency_key", idempotency_key),
            )
        # The key is unique across the file, so no resend of it can succeed.
        except IntegrityError as exc:
            if "idempotency_key" not in str(exc.orig):
                raise
            msg = f"Idempotency key {idempotency_key} belongs to another change"
            raise GraphQLError(
                msg, extensions={"code": InvalidInputError.code}
            ) from exc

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
            read_only=info.context.views_read_only,
        )
        async with aclosing(changes):
            try:
                async for batch in changes:
                    yield [ViewChange.from_pydantic(change) for change in batch]
            except InvalidInputError as exc:
                raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
