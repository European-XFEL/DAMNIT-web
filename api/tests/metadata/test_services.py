import pytest

from damnit_api._mymdc.clients import MyMdCClientMock
from damnit_api.metadata.services import _fetch_proposal_meta, _search_damnit_dir
from damnit_api.shared.settings import settings

from ..conftest import MYMDC_CASSETTE


class GpfsMyMdCClientMock(MyMdCClientMock):
    """Gives the real folder of a proposal, where the cassette holds a relative one."""

    async def _get_proposal_by_number(self, number):
        proposal = await super()._get_proposal_by_number(number)
        return proposal | {
            "def_proposal_path": "/gpfs/exfel/exp/FXE/201730/p900001/raw"
        }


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
