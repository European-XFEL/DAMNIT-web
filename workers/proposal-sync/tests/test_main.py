import asyncio

import pytest
from damnit_web.mymdc.settings import MyMdCHTTPSettings
from damnit_web.proposal_sync.__main__ import _sync
from damnit_web.proposal_sync.settings import Settings


class _IdleError(Exception):
    pass


async def _end_the_idle(_event):  # ruff: ignore[unused-async]  # stands in for asyncio.Event.wait
    msg = "the sync idles"
    raise _IdleError(msg)


@pytest.mark.asyncio
async def test_the_sync_in_local_mode_idles_rather_than_exits(monkeypatch, tmp_path):
    mymdc = MyMdCHTTPSettings.model_validate({
        "client_id": "proposal-sync",
        "client_secret": "secret",
        "email": "da@xfel.eu",
        "token_url": "https://in.xfel.eu/metadata/token",
        "base_url": "https://in.xfel.eu/metadata",
    })
    settings = Settings(
        damnit_path=tmp_path,
        proposals_db_path=tmp_path / "proposals.sqlite",
        mymdc=mymdc,
    )
    monkeypatch.setattr(asyncio.Event, "wait", _end_the_idle)

    with pytest.raises(_IdleError, match="the sync idles"):
        # Without the idle, this timeout ends any passes the sync starts.
        await asyncio.wait_for(_sync(settings), timeout=5)


@pytest.mark.asyncio
async def test_the_sync_with_no_mymdc_settings_idles_rather_than_exits(
    monkeypatch, tmp_path
):
    settings = Settings(proposals_db_path=tmp_path / "proposals.sqlite", mymdc=None)
    monkeypatch.setattr(asyncio.Event, "wait", _end_the_idle)

    with pytest.raises(_IdleError, match="the sync idles"):
        await asyncio.wait_for(_sync(settings), timeout=5)
