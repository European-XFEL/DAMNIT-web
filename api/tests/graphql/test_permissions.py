"""Unit tests for the real bodies of the Strawberry permission classes.

The schema-level tests in `test_queries.py`/`test_subscriptions.py` mock
`has_permission`, so these tests exercise the actual logic directly. The last section
checks that the app's fields and write routes hold their permission.
"""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from strawberry.exceptions import StrawberryGraphQLError

from damnit_api.auth.permissions import (
    IsAuthenticated,
    IsProposalViewer,
    IsProposalWriter,
)
from damnit_api.main import create_app
from damnit_api.shared.errors import ForbiddenError
from damnit_api.shared.gql import get_gql_app
from damnit_api.shared.settings import settings


def _info(context: Any) -> Any:
    return SimpleNamespace(context=context)


def _context(*, oauth_user: Any = "oauth", user: Any = "resolved-user") -> Any:
    return SimpleNamespace(
        oauth_user=oauth_user,
        get_user=AsyncMock(return_value=user),
        mymdc="mymdc-client",
    )


# -----------------------------------------------------------------------------
# IsAuthenticated


@pytest.mark.asyncio
async def test_is_authenticated_no_context():
    assert await IsAuthenticated().has_permission(None, _info(None)) is False


@pytest.mark.asyncio
async def test_is_authenticated_no_oauth_user():
    perm = IsAuthenticated()
    info = _info(_context(oauth_user=None))

    # Refused
    assert await perm.has_permission(None, info) is False

    # Answered with its code
    with pytest.raises(StrawberryGraphQLError, match="required") as excinfo:
        perm.on_unauthorized()
    assert excinfo.value.extensions == {"code": 401}


@pytest.mark.asyncio
async def test_is_authenticated_with_oauth_user():
    info = _info(_context(oauth_user="oauth"))
    assert await IsAuthenticated().has_permission(None, info) is True


# -----------------------------------------------------------------------------
# IsProposalViewer


@pytest.mark.asyncio
async def test_is_proposal_viewer_missing_database():
    """Database input is required for proposal authorization, if it's missing that
    should be a specific error."""
    info = _info(_context())
    with pytest.raises(StrawberryGraphQLError, match="misconfigured"):
        await IsProposalViewer().has_permission(None, info)


@pytest.mark.asyncio
async def test_is_proposal_viewer_none_proposal():
    info = _info(_context())
    database = SimpleNamespace(proposal=None)
    result = await IsProposalViewer().has_permission(None, info, database=database)
    assert result is False


@pytest.mark.asyncio
async def test_is_proposal_viewer_malformed_proposal():
    # Parsing fails before any user resolution / network call, so no mocks needed.
    perm = IsProposalViewer()
    info = _info(_context())
    database = SimpleNamespace(proposal="not-a-number")

    with pytest.raises(StrawberryGraphQLError, match=r"Invalid proposal identifier\."):
        await perm.has_permission(None, info, database=database)
    assert perm.message == "Access to this proposal is forbidden."


@pytest.mark.asyncio
async def test_is_proposal_viewer_allowed(mocker):
    check = mocker.patch(
        "damnit_api.auth.permissions.check_user_may_view",
        new_callable=mocker.AsyncMock,
    )
    ctx = _context(user="resolved-user")
    database = SimpleNamespace(proposal="p1234")

    result = await IsProposalViewer().has_permission(
        None, _info(ctx), database=database
    )
    assert result is True
    ctx.get_user.assert_awaited_once()
    check.assert_awaited_once_with(1234, "resolved-user")


@pytest.mark.asyncio
async def test_is_proposal_viewer_safe_upstream_error():
    """Upstream errors should not leak info to the client."""
    ctx = _context()
    ctx.get_user.side_effect = RuntimeError(
        "https://in.xfel.eu/metadata/api/ sensitive error beep boop"
    )
    database = SimpleNamespace(proposal="p1234")

    with pytest.raises(StrawberryGraphQLError) as excinfo:
        await IsProposalViewer().has_permission(None, _info(ctx), database=database)
    assert "sensitive error beep boop" not in str(excinfo.value)
    # With no code, a client tries again rather than reading a refusal
    assert not excinfo.value.extensions


@pytest.mark.asyncio
async def test_is_proposal_viewer_forbidden(mocker):
    mocker.patch(
        "damnit_api.auth.permissions.check_user_may_view",
        new_callable=mocker.AsyncMock,
        side_effect=ForbiddenError("nope"),
    )
    perm = IsProposalViewer()
    database = SimpleNamespace(proposal="1234")

    # Refused
    result = await perm.has_permission(None, _info(_context()), database=database)
    assert result is False

    # Answered with its code
    with pytest.raises(StrawberryGraphQLError, match="Access to") as excinfo:
        perm.on_unauthorized()
    assert excinfo.value.extensions == {"code": 403}


# -----------------------------------------------------------------------------
# IsProposalWriter


@pytest.mark.asyncio
async def test_is_proposal_writer_allowed(mocker):
    check = mocker.patch(
        "damnit_api.auth.permissions.check_user_may_write",
        new_callable=mocker.AsyncMock,
    )
    database = SimpleNamespace(proposal="p1234")

    result = await IsProposalWriter().has_permission(
        None, _info(_context(user="resolved-user")), database=database
    )
    assert result is True
    check.assert_awaited_once_with("mymdc-client", 1234, "resolved-user")


@pytest.mark.asyncio
async def test_is_proposal_writer_forbidden(mocker):
    mocker.patch(
        "damnit_api.auth.permissions.check_user_may_write",
        new_callable=mocker.AsyncMock,
        side_effect=ForbiddenError("nope"),
    )
    perm = IsProposalWriter()
    database = SimpleNamespace(proposal="1234")

    # Refused
    result = await perm.has_permission(None, _info(_context()), database=database)
    assert result is False

    # Answered with its code
    with pytest.raises(StrawberryGraphQLError, match="Writing to") as excinfo:
        perm.on_unauthorized()
    assert excinfo.value.extensions == {"code": 403}


@pytest.mark.asyncio
async def test_is_proposal_writer_safe_upstream_error(mocker):
    mocker.patch(
        "damnit_api.auth.permissions.check_user_may_write",
        new_callable=mocker.AsyncMock,
        side_effect=RuntimeError(
            "https://in.xfel.eu/metadata/api/ sensitive error beep boop"
        ),
    )
    database = SimpleNamespace(proposal="p1234")

    with pytest.raises(StrawberryGraphQLError) as excinfo:
        await IsProposalWriter().has_permission(
            None, _info(_context()), database=database
        )
    assert "sensitive error beep boop" not in str(excinfo.value)


# -----------------------------------------------------------------------------
# Every field and write route has its check


@pytest.fixture
def web_app(monkeypatch):
    """The app as the central site runs it, started, since startup adds the routes."""

    async def noop_bootstrap(_settings):
        pass

    monkeypatch.setattr("damnit_api.auth.bootstrap", noop_bootstrap)
    monkeypatch.setattr(settings, "damnit_path", None)

    app = create_app()
    with TestClient(app):
        yield app


def _root_fields(root_type: Any) -> list[Any]:
    return root_type.__strawberry_definition__.fields if root_type else []


def test_every_proposal_field_and_mutation_holds_its_permission():
    schema: Any = get_gql_app().schema
    mutations = _root_fields(schema.mutation)
    root_fields = [
        *_root_fields(schema.query),
        *_root_fields(schema.subscription),
        *mutations,
    ]

    proposal_fields = [
        field
        for field in root_fields
        if "database" in [argument.python_name for argument in field.arguments]
    ]
    assert {"runs", "metadata", "extracted_data", "run_updates"} <= {
        field.python_name for field in proposal_fields
    }
    assert [
        field.python_name
        for field in proposal_fields
        if not any(issubclass(p, IsProposalViewer) for p in field.permission_classes)
    ] == []

    # Holds for no field until the schema has its first mutation
    assert [
        field.python_name
        for field in mutations
        if IsProposalWriter not in field.permission_classes
    ] == []


def test_every_write_route_is_listed_with_its_check(web_app):
    write_routes = {
        (method, route.path)
        for route in iter_route_contexts(web_app.routes)
        for method in route.methods or ()
        if method not in {"GET", "HEAD", "OPTIONS"}
    }

    assert write_routes == {
        ("POST", "/graphql"),  # the permissions of each field, checked above
        ("POST", "/oauth/logout"),  # none, it ends only the caller's own session
    }
