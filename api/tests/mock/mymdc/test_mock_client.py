"""Tests checking that cassette MyMdC mock serves the committed cassette data
correctly.
"""

from pathlib import Path

import pytest
from damnit_web.mymdc.clients import MyMdCClientMock, MyMdCMockMissError
from damnit_web.mymdc.ports import MyMdCWritesOffError

from .identity_map import FAKE_USER, RECORDED_PROPOSALS

CASSETTE = Path(__file__).parent / "mymdc.yaml"

pytestmark = pytest.mark.asyncio


@pytest.fixture
def mock_client() -> MyMdCClientMock:
    return MyMdCClientMock(cassette_file=CASSETTE)


async def test_get_proposal_by_number(mock_client):
    proposal = await mock_client.get_proposal_by_number(900000)
    assert proposal.number == 900000
    assert proposal.def_proposal_path is not None


async def test_get_user_by_id_is_scrubbed(mock_client):
    user = await mock_client.get_user_by_id(1101)
    assert user.email == FAKE_USER["email"]
    assert user.name == FAKE_USER["name"]


async def test_get_user_proposals_truncated_to_recorded(mock_client):
    proposals = await mock_client.get_user_proposals("e2etester")
    numbers = [p.proposal_number for p in proposals.root]
    assert sorted(numbers) == sorted(RECORDED_PROPOSALS)


async def test_get_cycle_by_id(mock_client):
    cycle = await mock_client.get_cycle_by_id(474)
    assert cycle is not None


async def test_the_mock_replays_the_recorded_runs_samples_and_run_types(mock_client):
    runs = await mock_client.get_runs(6996)
    samples = await mock_client.get_samples(1101)
    run_types = await mock_client.get_run_types(1101)

    assert (len(runs), len(samples), len(run_types)) == (429, 81, 10)
    assert samples[0].name == "Apoferritin"
    assert run_types[0].name == "Calibration - Dark HG"


async def test_the_mock_replays_every_recorded_page_of_a_run_list(mock_client):
    runs = await mock_client.get_runs(5397)

    assert len(runs) == 544


async def test_a_saved_description_shows_in_the_next_run_list(mock_client):
    [first, *_] = await mock_client.get_runs(6996)

    await mock_client.save_run_description(first.id, "beam lost")
    [saved, *_] = await mock_client.get_runs(6996)

    assert (saved.id, saved.description) == (first.id, "beam lost")


async def test_a_mock_with_writes_off_refuses_a_save():
    client = MyMdCClientMock(cassette_file=CASSETTE, allow_writes=False)
    [first, *_] = await client.get_runs(6996)

    with pytest.raises(MyMdCWritesOffError, match=f"run {first.id} was not saved"):
        await client.save_run_description(first.id, "beam lost")


async def test_a_save_by_run_number_is_refused_as_an_unrecorded_run(mock_client):
    [first, *_] = await mock_client.get_runs(6996)
    number = first.run_number

    with pytest.raises(MyMdCMockMissError, match=f"no recorded run {number},"):
        await mock_client.save_run_description(number, "beam lost")


async def test_missing_entity_raises_helpful_error(mock_client):
    with pytest.raises(MyMdCMockMissError, match="re-record"):
        await mock_client._get_proposal_by_number(123456)


async def test_no_cassette_configured_raises(tmp_path):
    client = MyMdCClientMock(cassette_file=tmp_path / "does-not-exist.yaml")
    with pytest.raises(MyMdCMockMissError, match="no cassette"):
        await client._get_user_by_id(1101)
