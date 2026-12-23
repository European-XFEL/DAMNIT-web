from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from damnit_web.databases import proposals
from damnit_web.databases.proposals.models import ProposalMetaBase
from damnit_web.databases.proposals.upsert import upsert_proposal_meta
from damnit_web.mymdc.clients import MyMdCClientMock
from damnit_web.mymdc.models import Proposal, User, UserProposals
from sqlalchemy.ext.asyncio import AsyncSession

from damnit_api.auth.models import DEV_USER
from damnit_api.auth.models import User as WebUser
from damnit_api.metadata.services import (
    _fetch_proposal_meta,
    _get_proposal_meta_many,
    _local_proposal_meta,
    _proposal_folder,
    _search_damnit_dir,
    check_user_may_write,
    get_proposals_by_semester,
    is_proposal_writer,
)
from damnit_api.shared.errors import ForbiddenError
from damnit_api.shared.settings import settings

from ..conftest import MYMDC_CASSETTE

PROPOSAL = 1234
LOGIN = "writer"
PI_ID = 1
PROPOSER_ID = 2
CONTACT_ID = 3
TEAM_ROLES = [
    (PI_ID, "pi", "ldap"),
    (PROPOSER_ID, "proposer", "ldap"),
    (CONTACT_ID, "contact", "ldap"),
]
PAST = (datetime.now(tz=UTC) - timedelta(days=30)).isoformat()
FUTURE = (datetime.now(tz=UTC) + timedelta(days=30)).isoformat()


def _proposal(*, release_at: str | None = PAST, flg_public=False, users_ids=()):
    return Proposal(
        id=1,
        number=PROPOSAL,
        title="test proposal",
        def_proposal_path="/gpfs/exfel/exp/SCS/202501/p001234/raw",
        instrument_identifier="SCS",
        instrument_id=1,
        instrument_cycle_id=1,
        principal_investigator_id=PI_ID,
        main_proposer_id=PROPOSER_ID,
        local_contact_id=CONTACT_ID,
        release_at=release_at,
        flg_public=flg_public,
        users_ids=list(users_ids),
    )


def _details_900001():
    return ProposalMetaBase(
        id=5,
        number=900001,
        cycle="201730",
        instrument="FXE",
        path="/gpfs/exfel/exp/FXE/201730/p900001",
        title="test proposal",
        principal_investigator="Test PI",
        start_date=datetime.fromisoformat("2017-07-04T14:23:52+02:00"),
        end_date=None,
        damnit_path="/gpfs/exfel/exp/FXE/201730/p900001/usr/Shared/amore",
    )


def _mymdc_user(uid):
    return User(email="x@example.com", first_name="X", last_name="Y", uid=uid)


def _http_error(user_id, status):
    request = httpx.Request("GET", f"https://in.xfel.eu/metadata/api/users/{user_id}")
    return httpx.HTTPStatusError(
        f"{status} for users/{user_id}",
        request=request,
        response=httpx.Response(status),
    )


@pytest.fixture
def user():
    """A web user the proposal is accessible to."""
    return WebUser.model_validate({
        **DEV_USER.model_dump(),
        "preferred_username": LOGIN,
        "proposals": [PROPOSAL],
    })


@pytest.fixture
def mymdc(monkeypatch):
    """A fake MyMdC client, outside local mode."""
    monkeypatch.setattr(settings, "damnit_path", None)
    return SimpleNamespace(
        fetch_user_proposals=AsyncMock(
            return_value=UserProposals.model_validate([{"proposal_number": PROPOSAL}])
        ),
        fetch_proposal_by_number=AsyncMock(return_value=_proposal()),
        get_user_by_id=AsyncMock(return_value=_mymdc_user("someone-else")),
    )


class GpfsMyMdCClientMock(MyMdCClientMock):
    """Gives the real folder of a proposal, where the cassette holds a relative one."""

    async def _get_proposal_by_number(self, number):
        proposal = await super()._get_proposal_by_number(number)
        return proposal | {
            "def_proposal_path": "/gpfs/exfel/exp/FXE/201730/p900001/raw"
        }


@pytest_asyncio.fixture
async def engine(tmp_path):
    """An async engine on a new, migrated `proposals.sqlite`."""
    path = tmp_path / "proposals.sqlite"
    await proposals.migrate(path)

    engine = await proposals.create_engine(path)
    yield engine
    await engine.dispose()


@pytest.mark.asyncio
async def test_only_amore_counts_as_the_damnit_folder(tmp_path):
    amore = tmp_path / "usr/Shared/amore"

    # Only amore-online exists
    (tmp_path / "usr/Shared/amore-online").mkdir(parents=True)
    assert await _search_damnit_dir(tmp_path) == (None, [amore])

    # amore exists too
    amore.mkdir()
    assert await _search_damnit_dir(tmp_path) == (amore, [amore])


@pytest.mark.asyncio
async def test_the_details_say_when_the_embargo_ends_and_if_the_data_is_open(
    recorded_mymdc,
):
    meta = await _fetch_proposal_meta(recorded_mymdc, 900001)

    assert str(meta.embargo_ends_at) == "2020-07-11 14:23:52+02:00"
    assert meta.open_data is True
    assert meta.details_read_at is not None
    assert meta.details_read_at > datetime.now(tz=UTC) - timedelta(minutes=1)


def test_a_proposal_mymdc_gives_an_empty_path_for_fails_with_a_value_error():
    with pytest.raises(ValueError, match="no path for proposal 900001"):
        _proposal_folder(900001, "")


def test_a_path_mymdc_places_under_raw_data_gives_its_proposal_folder(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "data_root", tmp_path)

    folder = _proposal_folder(700005, "/gpfs/exfel/d/raw/XMPL/202550/p700005")

    assert folder == tmp_path / "XMPL/202550/p700005"


@pytest.mark.asyncio
async def test_a_row_another_process_stored_first_is_updated_not_inserted_twice(
    recorded_mymdc, engine
):
    details = await _fetch_proposal_meta(recorded_mymdc, 900001)
    async with engine.begin() as connection:
        await connection.exec_driver_sql(
            "INSERT INTO proposal_meta (id, number, cycle, instrument, path, title,"
            " principal_investigator, damnit_paths_searched, proposal_read_only,"
            " open_data, created_at, updated_at)"
            " VALUES (?, 900001, '201730', 'FXE', '', 'Stale', 'X', '[]', 0, 0,"
            " '2000-01-01 00:00:00', '2000-01-01 00:00:00')",
            (details.id,),
        )

    async with AsyncSession(engine) as session:
        await upsert_proposal_meta(session, details)
        await session.commit()

    async with engine.connect() as connection:
        result = await connection.exec_driver_sql(
            "SELECT number, title, open_data, created_at,"
            " updated_at > '2000-01-01 00:00:00' FROM proposal_meta"
        )
        rows = result.fetchall()
    assert rows == [(900001, details.title, 1, "2000-01-01 00:00:00", 1)]


@pytest.mark.asyncio
async def test_start_after_with_a_zone_keeps_the_proposals_that_start_later(
    recorded_mymdc, engine
):
    async with AsyncSession(engine) as session:
        await upsert_proposal_meta(session, _details_900001())
        await session.commit()

    async def numbers_after(start_after):
        async with AsyncSession(engine) as session:
            rows = await _get_proposal_meta_many(
                recorded_mymdc,
                [900001],
                session,
                only_with_damnit=False,
                start_after=start_after,
            )
        return [row.number for row in rows]

    # 900001 starts on 2017-07-04 at 14:23:52 in Hamburg, 12:23:52 UTC
    assert await numbers_after(datetime(2017, 7, 4, 12, tzinfo=UTC)) == [900001]
    assert await numbers_after(datetime(2017, 7, 4, 12, 30, tzinfo=UTC)) == []


@pytest.mark.asyncio
async def test_a_stored_proposal_with_no_start_date_is_left_off_the_semester_list(
    engine,
):
    undated = _details_900001().model_copy(update={"start_date": None})

    async with AsyncSession(engine) as session:
        # Stored with its start date
        await upsert_proposal_meta(session, _details_900001())
        assert await get_proposals_by_semester(session, [900001]) == {
            "201702": [900001]
        }

        # Stored again with none
        await upsert_proposal_meta(session, undated)
        assert await get_proposals_by_semester(session, [900001]) == {}


@pytest.mark.asyncio
async def test_a_mymdc_folder_under_gpfs_exfel_exp_is_found_under_the_data_root(
    tmp_path, monkeypatch
):
    amore = tmp_path / "FXE/201730/p900001/usr/Shared/amore"
    amore.mkdir(parents=True)
    monkeypatch.setattr(settings, "data_root", tmp_path)
    client = GpfsMyMdCClientMock(cassette_file=MYMDC_CASSETTE)

    meta = await _fetch_proposal_meta(client, 900001)

    assert meta.path == str(tmp_path / "FXE/201730/p900001")
    assert meta.damnit_path == str(amore)


@pytest.mark.asyncio
async def test_a_mymdc_folder_elsewhere_stays_where_mymdc_puts_it(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "data_root", tmp_path)
    client = MyMdCClientMock(cassette_file=MYMDC_CASSETTE)

    meta = await _fetch_proposal_meta(client, 900001)

    assert meta.path == "tests/mock/data/gpfs/exfel/exp/FXE/201730/p900001"


# -----------------------------------------------------------------------------
# Under embargo


@pytest.mark.asyncio
async def test_anyone_with_access_writes_before_the_release_date(mymdc):
    mymdc.fetch_proposal_by_number.return_value = _proposal(release_at=FUTURE)

    assert await is_proposal_writer(mymdc, PROPOSAL, LOGIN) is True


@pytest.mark.asyncio
async def test_anyone_with_access_writes_with_no_release_date(mymdc):
    mymdc.fetch_proposal_by_number.return_value = _proposal(release_at=None)

    assert await is_proposal_writer(mymdc, PROPOSAL, LOGIN) is True


# -----------------------------------------------------------------------------
# Team


@pytest.mark.asyncio
async def test_team_member_writes_after_the_release_date_with_no_user_request(mymdc):
    mymdc.fetch_proposal_by_number.return_value = _proposal(
        users_ids=[(7, LOGIN, "ldap")]
    )

    assert await is_proposal_writer(mymdc, PROPOSAL, LOGIN) is True
    mymdc.get_user_by_id.assert_not_awaited()


@pytest.mark.asyncio
async def test_pi_missing_from_users_ids_writes_after_the_release_date(mymdc):
    mymdc.get_user_by_id.side_effect = lambda user_id: _mymdc_user(
        LOGIN if user_id == PI_ID else "someone-else"
    )

    assert await is_proposal_writer(mymdc, PROPOSAL, LOGIN) is True


@pytest.mark.asyncio
async def test_pi_writes_while_the_local_contact_lookup_fails(mymdc):
    def get_user_by_id(user_id):
        if user_id == CONTACT_ID:
            raise _http_error(user_id, 503)

        return _mymdc_user(LOGIN if user_id == PI_ID else "someone-else")

    mymdc.get_user_by_id.side_effect = get_user_by_id

    assert await is_proposal_writer(mymdc, PROPOSAL, LOGIN) is True


@pytest.mark.asyncio
async def test_outsider_check_requests_only_the_team_ids_without_login(mymdc):
    mymdc.fetch_proposal_by_number.return_value = _proposal(
        users_ids=[(PI_ID, "pi", "keycloak_openid")]
    )

    assert await is_proposal_writer(mymdc, PROPOSAL, LOGIN) is False
    assert {call.args for call in mymdc.get_user_by_id.await_args_list} == {
        (PROPOSER_ID,),
        (CONTACT_ID,),
    }


# -----------------------------------------------------------------------------
# Refusals


@pytest.mark.asyncio
async def test_user_without_access_is_refused_before_any_mymdc_read(mymdc, user):
    user.proposals = []

    with pytest.raises(ForbiddenError, match="not authorized for proposal 1234"):
        await check_user_may_write(mymdc, PROPOSAL, user)

    mymdc.fetch_user_proposals.assert_not_awaited()
    mymdc.fetch_proposal_by_number.assert_not_awaited()


@pytest.mark.asyncio
async def test_outsider_is_refused_after_the_release_date(mymdc, user):
    mymdc.fetch_proposal_by_number.return_value = _proposal(release_at=PAST)

    with pytest.raises(ForbiddenError, match="may not write to proposal 1234"):
        await check_user_may_write(mymdc, PROPOSAL, user)


@pytest.mark.asyncio
async def test_outsider_is_refused_when_a_role_user_no_longer_exists(mymdc, user):
    def get_user_by_id(user_id):
        if user_id == CONTACT_ID:
            raise _http_error(user_id, 404)

        return _mymdc_user("someone-else")

    mymdc.get_user_by_id.side_effect = get_user_by_id

    with pytest.raises(ForbiddenError, match="may not write to proposal 1234"):
        await check_user_may_write(mymdc, PROPOSAL, user)


@pytest.mark.asyncio
async def test_outsider_is_refused_on_a_public_proposal_under_embargo(mymdc, user):
    mymdc.fetch_proposal_by_number.return_value = _proposal(
        release_at=FUTURE, flg_public=True
    )

    with pytest.raises(ForbiddenError, match="may not write to proposal 1234"):
        await check_user_may_write(mymdc, PROPOSAL, user)


@pytest.mark.asyncio
async def test_team_member_removed_is_refused_at_the_next_write(
    mocker, monkeypatch, user
):
    monkeypatch.setattr(settings, "damnit_path", None)
    # A real port, cache included, whose proposal reads return each team in turn
    mocker.patch.object(
        MyMdCClientMock,
        "_get_proposal_by_number",
        side_effect=[
            _proposal(users_ids=[*TEAM_ROLES, (7, LOGIN, "ldap")]).model_dump(),
            _proposal(users_ids=TEAM_ROLES).model_dump(),
        ],
    )
    mocker.patch.object(
        MyMdCClientMock,
        "_get_user_proposals",
        return_value=[{"proposal_number": PROPOSAL}],
    )
    client = MyMdCClientMock()

    # On the team
    await check_user_may_write(client, PROPOSAL, user)

    # Removed from it
    with pytest.raises(ForbiddenError, match="may not write to proposal 1234"):
        await check_user_may_write(client, PROPOSAL, user)


@pytest.mark.asyncio
async def test_user_who_lost_access_is_refused_at_the_next_write(
    mocker, monkeypatch, user
):
    monkeypatch.setattr(settings, "damnit_path", None)
    mocker.patch.object(
        MyMdCClientMock,
        "_get_proposal_by_number",
        return_value=_proposal(release_at=FUTURE).model_dump(),
    )
    # A real port, cache included, whose proposal lists return each list in turn
    mocker.patch.object(
        MyMdCClientMock,
        "_get_user_proposals",
        side_effect=[[{"proposal_number": PROPOSAL}], []],
    )
    client = MyMdCClientMock()

    # Accessible, under embargo
    await check_user_may_write(client, PROPOSAL, user)

    # No longer accessible, while the cached `user.proposals` still lists it
    with pytest.raises(ForbiddenError, match="may not write to proposal 1234"):
        await check_user_may_write(client, PROPOSAL, user)


# -----------------------------------------------------------------------------
# Failures and local mode


@pytest.mark.asyncio
async def test_mymdc_failure_is_not_a_refusal(mymdc, user):
    mymdc.fetch_proposal_by_number.side_effect = httpx.ConnectError("down")

    with pytest.raises(httpx.ConnectError, match="down"):
        await check_user_may_write(mymdc, PROPOSAL, user)


@pytest.mark.asyncio
async def test_failed_role_lookup_is_not_a_refusal_when_no_role_matches(mymdc, user):
    def get_user_by_id(user_id):
        if user_id == CONTACT_ID:
            raise _http_error(user_id, 503)

        return _mymdc_user("someone-else")

    mymdc.get_user_by_id.side_effect = get_user_by_id

    with pytest.raises(httpx.HTTPStatusError, match="503 for users/3"):
        await check_user_may_write(mymdc, PROPOSAL, user)


@pytest.mark.asyncio
async def test_local_mode_writes_without_mymdc(mymdc, monkeypatch, tmp_path, user):
    monkeypatch.setattr(settings, "damnit_path", tmp_path)
    user.proposals = []

    await check_user_may_write(mymdc, PROPOSAL, user)

    mymdc.fetch_proposal_by_number.assert_not_awaited()


def test_local_mode_serves_an_eight_digit_desy_beamtime(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "damnit_path", tmp_path)

    meta = _local_proposal_meta(11024560)

    assert meta.number == 11024560
