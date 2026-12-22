"""Bootstrapping code for MyMdC client instantiation."""

from typing import TYPE_CHECKING

from damnit_web.mymdc.clients import create_client

from .. import get_logger

if TYPE_CHECKING:
    from ..shared.settings import Settings

logger = get_logger()


async def bootstrap(settings: "Settings", request_interval: float = 0):
    """Bootstrap MyMdC client based on the current settings, saving the instance to the
    global [`damnit_api._mymdc.CLIENT`] variable. `request_interval`, in seconds, goes
    to `create_client`.

    Calling this multiple times will have no effect after the first call, but will log a
    warning."""
    import damnit_api._mymdc

    if damnit_api._mymdc.CLIENT is None:
        await logger.ainfo("Initialising MyMdC client")
        damnit_api._mymdc.CLIENT = await create_client(settings.mymdc, request_interval)
    else:
        await logger.awarning("MyMdC client already initialised")
