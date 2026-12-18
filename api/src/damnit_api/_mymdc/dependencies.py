from typing import Annotated

from damnit_web.mymdc import clients
from fastapi import Depends

from .. import _mymdc


async def get_client() -> clients.MyMdCClient:  # ruff: ignore[unused-async]  # async first
    if _mymdc.CLIENT is None:
        msg = "MyMdC client has not been initialized. Call bootstrap() first."
        raise RuntimeError(msg)

    return _mymdc.CLIENT


MyMdCClient = Annotated[clients.MyMdCClient, Depends(get_client)]
"""Type alias for the MyMdC client dependency."""
