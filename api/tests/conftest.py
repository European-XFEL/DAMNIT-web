import shutil
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from damnit.backend.db import DamnitDB, ReducedData
from damnit.backend.user_variables import UserEditableVariable
from damnit_web.databases import views

from damnit_api.graphql import subscriptions
from damnit_api.graphql.metadata import fetch_metadata
from damnit_api.runs.repository import async_active_proposal, async_table
from damnit_api.runs.session import DatabaseSessionManager

MOCK_DIR = Path(__file__).parent / "mock"
PROPOSALS_DIR = MOCK_DIR / "proposals"
ALL_VALUE_TYPES_DIR = PROPOSALS_DIR / "all-value-types"
NO_RUNS_DIR = PROPOSALS_DIR / "no-runs"
MYMDC_CASSETTE = MOCK_DIR / "mymdc" / "mymdc.yaml"


@pytest.fixture(autouse=True)
def _clear_caches():
    def _clear():
        DatabaseSessionManager.registry.clear()
        async_table.cache_clear()
        async_active_proposal.cache_clear()
        fetch_metadata.cache_clear()
        subscriptions.poll_proposal.cache_clear()
        subscriptions._last_seen_timestamp.clear()

    _clear()
    yield
    _clear()


@pytest.fixture(autouse=True)
def _reset_bootstrap_globals():
    """Reset the clients/engines cached in module-level globals between tests.

    !!! warning

        Without it, later tests keep the first test's OIDC client and engine, so their
        cassettes cannot replay alone and their own `settings.proposals_db_path` is
        ignored.
    """
    import damnit_api._db
    import damnit_api._mymdc
    import damnit_api.auth

    def _reset():
        damnit_api.auth.__CLIENT = None
        damnit_api._mymdc.CLIENT = None
        damnit_api._db.__ENGINE = None
        damnit_api._db.__SESSION_LOCAL = None

    _reset()
    yield
    _reset()


@pytest.fixture(autouse=True)
def _force_mock_mymdc(monkeypatch):
    """Always run against the cassette-backed MyMdC mock.

    `Settings()` reads `DW_API_MYMDC__*` from the environment, which selects the real
    HTTP client.
    """
    from damnit_web.mymdc.settings import MyMdCMockSettings

    from damnit_api.shared.settings import settings

    monkeypatch.setattr(
        settings, "mymdc", MyMdCMockSettings(cassette_file=MYMDC_CASSETTE)
    )


@pytest.fixture
def recorded_mymdc():
    from damnit_web.mymdc.clients import MyMdCClientMock

    return MyMdCClientMock(cassette_file=MYMDC_CASSETTE)


@pytest.fixture(autouse=True)
def _fresh_views_db(tmp_path, monkeypatch):
    """Keep every app started by a test out of the repo's `databases/views.sqlite`."""
    from damnit_api.shared.settings import settings

    monkeypatch.setattr(settings, "views_db_path", tmp_path / "views.sqlite")


@pytest.fixture(autouse=True)
def _fresh_app_db(tmp_path, monkeypatch):
    """Point the app at a new proposals database, which it migrates at startup.

    Keeps every app started by a test out of the repo's dev
    `databases/proposals.sqlite`.
    """
    from damnit_api.shared.settings import settings

    monkeypatch.setattr(settings, "proposals_db_path", tmp_path / "proposals.sqlite")


@pytest_asyncio.fixture
async def views_db():
    """The engine of a freshly migrated `views.sqlite`, the file the app opens."""
    from damnit_api.shared.settings import settings

    async with views.open_engine(settings.views_db_path) as engine:
        yield engine


def patch_permissions(
    mocker, *, authenticated: bool, viewer: bool, writer: bool | None = None
) -> None:
    """`writer` follows `viewer` unless given, so a test can let a user view only."""
    mocker.patch(
        "damnit_api.auth.permissions.IsAuthenticated.has_permission",
        new_callable=mocker.AsyncMock,
        return_value=authenticated,
    )
    mocker.patch(
        "damnit_api.auth.permissions.IsProposalViewer.has_permission",
        new_callable=mocker.AsyncMock,
        return_value=viewer,
    )
    # Without its own patch, `IsProposalWriter` inherits the viewer's and cannot differ
    mocker.patch(
        "damnit_api.auth.permissions.IsProposalWriter.has_permission",
        new_callable=mocker.AsyncMock,
        return_value=viewer if writer is None else writer,
    )


@pytest.fixture
def bypass_proposal_permission(mocker):
    """Bypass all proposal permission checks so tests focus on resolver logic."""
    patch_permissions(mocker, authenticated=True, viewer=True)


@pytest.fixture
def damnit_dir():
    """The DAMNIT folder `local_client` serves; parametrize it to serve another."""
    return ALL_VALUE_TYPES_DIR


@pytest.fixture
def edited_damnit_dir(tmp_path):
    """A copy of the mock proposal, with a comment on run 1 and a user variable."""
    damnit_dir = tmp_path / "damnit"
    shutil.copytree(ALL_VALUE_TYPES_DIR, damnit_dir)
    with DamnitDB.from_dir(damnit_dir) as db:
        db.set_variable(
            999001, 1, "comment", ReducedData("Beam lost"), provenance="manual-input"
        )
        db.add_user_variable(
            UserEditableVariable("sample_temp", "Sample temperature", "number")
        )

    return damnit_dir


@pytest_asyncio.fixture
async def local_client(monkeypatch, damnit_dir):
    """HTTPX client for the ASGI app in local mode, serving `damnit_dir`.

    Local mode logs nobody in and makes no outbound call, so it needs no cassette.
    """
    from damnit_api.main import create_app
    from damnit_api.shared.settings import settings

    # Settings switch to local mode only when built, so set what the switch sets
    monkeypatch.setattr(settings, "damnit_path", damnit_dir)
    monkeypatch.setattr(settings, "auth", None)

    app = create_app()
    async with LifespanManager(app) as manager:
        transport = httpx.ASGITransport(app=manager.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            yield client
