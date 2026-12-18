import httpx
import pytest
from damnit_web.mymdc.clients import MyMdCClientMock
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import damnit_api._db
from damnit_api._mymdc.dependencies import get_client
from damnit_api.auth.models import OAuthUserInfo
from damnit_api.main import create_app
from damnit_api.shared.settings import settings

from ..conftest import MYMDC_CASSETTE

# Each TestClient runs the app in a loop of its own, so the MyMdC port's
# alru_caches, bound to an earlier loop, warn as they reset.
pytestmark = pytest.mark.filterwarnings("ignore::async_lru.AlruCacheLoopResetWarning")

USER = OAuthUserInfo(
    email="e2e-tester@example.org",
    family_name="Tester",
    given_name="E2e",
    name="E2e Tester",
    preferred_username="e2etester",
)


@pytest.fixture
def mymdc_down(mocker):
    """MyMdC refuses the user's proposal list until the test stops this patch."""
    return mocker.patch.object(
        MyMdCClientMock,
        "_get_user_proposals",
        side_effect=httpx.ConnectError("Connection refused"),
    )


@pytest.fixture
def app(monkeypatch):
    async def noop_bootstrap(_settings):
        pass

    monkeypatch.setattr("damnit_api.auth.bootstrap", noop_bootstrap)
    monkeypatch.setattr("damnit_api._mymdc.bootstrap", noop_bootstrap)
    # Local mode answers `get_user` without asking MyMdC.
    monkeypatch.setattr(settings, "damnit_path", None)

    mymdc = MyMdCClientMock(cassette_file=MYMDC_CASSETTE)
    app = create_app()
    app.dependency_overrides[OAuthUserInfo.from_connection] = lambda: USER
    app.dependency_overrides[get_client] = lambda: mymdc

    return app


@pytest.fixture
def client(app):
    with TestClient(app) as client:
        yield client

        # The app never disposes its engine, whose connections need this loop.
        client.portal.call(damnit_api._db.__ENGINE.dispose)  # pyright: ignore[reportOptionalMemberAccess]


def start_live_updates(client):
    """Send the handshake the browser sends, and return the server's answer."""
    with client.websocket_connect(
        "/graphql", subprotocols=["graphql-transport-ws"]
    ) as websocket:
        websocket.send_json({"type": "connection_init"})
        return websocket.receive_json()


def test_a_handshake_is_rejected_for_a_retry_while_mymdc_fails(client, mymdc_down):
    with pytest.raises(WebSocketDisconnect) as closed:
        start_live_updates(client)

    # graphql-ws retries a 4403 close with its back-off.
    assert closed.value.code == 4403


def test_a_retried_handshake_is_acknowledged_once_mymdc_answers(
    client, mocker, mymdc_down
):
    # MyMdC is down
    with pytest.raises(WebSocketDisconnect):
        start_live_updates(client)

    # MyMdC answers again
    mocker.stop(mymdc_down)
    assert start_live_updates(client) == {"type": "connection_ack"}


@pytest.mark.usefixtures("bypass_proposal_permission")
def test_a_change_to_a_saved_view_over_live_updates_is_refused(client):
    with client.websocket_connect(
        "/graphql", subprotocols=["graphql-transport-ws"]
    ) as websocket:
        websocket.send_json({"type": "connection_init"})
        assert websocket.receive_json() == {"type": "connection_ack"}

        websocket.send_json({
            "id": "1",
            "type": "subscribe",
            "payload": {
                "query": """
                    mutation {
                      change_default_view(
                        database: {proposal: "999001"}
                        kind: TABLE
                        patch: {columnVisibility: {run_length: false}}
                        tab_id: "tab-1"
                        idempotency_key: "op-1"
                      ) {
                        last_change_id
                      }
                    }
                """
            },
        })
        refused = websocket.receive_json()

    assert refused["type"] == "next"
    assert refused["payload"]["data"] is None
    error = refused["payload"]["errors"][0]
    assert error["message"] == "Send a change over HTTP, not over live updates."
    assert error["extensions"] == {"code": 403}


@pytest.mark.usefixtures("bypass_proposal_permission")
def test_a_run_comment_save_over_live_updates_is_refused(client):
    with client.websocket_connect(
        "/graphql", subprotocols=["graphql-transport-ws"]
    ) as websocket:
        websocket.send_json({"type": "connection_init"})
        assert websocket.receive_json() == {"type": "connection_ack"}

        websocket.send_json({
            "id": "1",
            "type": "subscribe",
            "payload": {
                "query": """
                    mutation {
                      save_comment(
                        database: {proposal: "999001"}
                        run: {proposal: "999001", run: 1}
                        text: "Beam back"
                      ) {
                        saved
                      }
                    }
                """
            },
        })
        refused = websocket.receive_json()

    assert refused["type"] == "next"
    assert refused["payload"]["data"] is None
    error = refused["payload"]["errors"][0]
    assert error["message"] == "Send a change over HTTP, not over live updates."
    assert error["extensions"] == {"code": 403}
