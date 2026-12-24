import base64
import json
from datetime import datetime

import pytest
from damnit_web.databases.proposals.models import ProposalMeta
from damnit_web.mymdc.clients import MyMdCClientMock
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from damnit_api.auth.bootstrap import get_oauth_client
from damnit_api.auth.routers import _sanitize_redirect_target
from damnit_api.main import create_app
from damnit_api.shared.settings import settings

USER = {"sub": "tester", "email": "tester@example.org", "name": "Tester"}
# A member of 6996, 900000, 900001 and 900549 in the MyMdC mock.
MEMBER = {
    "email": "e2etester@example.org",
    "family_name": "Tester",
    "given_name": "E2E",
    "name": "E2E Tester",
    "preferred_username": "e2etester",
}
PROPOSAL_PAGE = "/app/proposal/6996?x=run&y=pulses"


class FakeOAuthClient:
    """XFEL SSO, answering at once with a signed-in user."""

    async def authorize_redirect(self, request, redirect_uri):
        return RedirectResponse("https://sso.example.org/authorize")

    async def authorize_access_token(self, request):
        return {"access_token": "token"}

    async def userinfo(self, token):
        return USER


@pytest.fixture
def client(monkeypatch):
    async def noop_bootstrap(settings):
        pass

    monkeypatch.setattr("damnit_api.auth.bootstrap", noop_bootstrap)

    app = create_app()
    app.dependency_overrides[get_oauth_client] = FakeOAuthClient
    with TestClient(app, follow_redirects=False) as client:
        yield client


def signed_in(client, user=USER):
    secret = settings.session_secret.get_secret_value()  # pyright: ignore[reportOptionalMemberAccess]
    payload = base64.b64encode(json.dumps({"user": user}).encode())
    client.cookies.set("session", TimestampSigner(secret).sign(payload).decode())
    return client


@pytest.mark.parametrize(
    "target",
    ["/app/proposal/6996", "/app/proposal/6996?x=run&y=pulses", "/app/home"],
)
def test_a_path_on_the_site_is_kept(target):
    assert _sanitize_redirect_target(target) == target


@pytest.mark.parametrize(
    "target",
    [
        None,
        "",
        "https://evil.example/app/home",
        "//evil.example",
        "/\\evil.example",
        "/\t/evil.example",
        "app/home",
    ],
)
def test_anything_else_lands_on_the_home_page(target):
    assert _sanitize_redirect_target(target) == "/app/home"


def test_a_signed_out_login_returns_to_the_page_it_was_given(client):
    login = client.get("/oauth/login", params={"redirect_uri": PROPOSAL_PAGE})
    assert login.headers["location"] == "https://sso.example.org/authorize"

    callback = client.get("/oauth/callback", params={"code": "c", "state": "s"})

    assert callback.status_code == 307
    assert callback.headers["location"] == PROPOSAL_PAGE


def test_a_signed_in_login_goes_straight_to_the_page(client):
    response = signed_in(client).get(
        "/oauth/login", params={"redirect_uri": PROPOSAL_PAGE}
    )

    assert response.status_code == 307
    assert response.headers["location"] == PROPOSAL_PAGE


@pytest.mark.asyncio
async def test_userinfo_sends_the_semesters_under_the_old_key_too(local_client):
    user = (await local_client.get("/oauth/userinfo")).json()

    assert user["proposals_by_semester"] == {"197001": [999001]}
    assert user["proposals_by_year_half"] == {"197001": [999001]}


def _proposal(id, number, start_date, damnit_path):
    return ProposalMeta(
        id=id,
        number=number,
        cycle="",
        instrument="",
        path="",
        title="",
        principal_investigator="",
        start_date=start_date,
        damnit_path=damnit_path,
    )


def test_userinfo_lists_the_stored_proposals_with_a_folder_by_semester(client, mocker):
    read_proposal = mocker.spy(MyMdCClientMock, "_get_proposal_by_number")
    february_2024 = datetime.fromisoformat("2024-02-01T15:19:00+01:00")
    june_2017 = datetime.fromisoformat("2017-06-29T18:13:51+02:00")
    july_2017 = datetime.fromisoformat("2017-07-04T14:23:52+02:00")
    url = f"sqlite:///{settings.proposals_db_path}"
    # The default pool would keep the file open after the session
    with Session(create_engine(url, poolclass=NullPool)) as session:
        session.add_all([
            _proposal(1101, 6996, february_2024, "/p006996/usr/Shared/amore"),
            _proposal(4, 900000, june_2017, "/p900000/usr/Shared/amore"),
            _proposal(5, 900001, july_2017, None),
            # Not accessible to MEMBER
            _proposal(6, 900002, july_2017, "/p900002/usr/Shared/amore"),
        ])
        session.commit()

    user = signed_in(client, MEMBER).get("/oauth/userinfo").json()

    assert user["proposals_by_semester"] == {"202401": [6996], "201701": [900000]}
    assert user["proposals_by_year_half"] == {"202401": [6996], "201701": [900000]}
    # 900549 has no stored row, which the old route read from MyMdC.
    assert read_proposal.call_count == 0
