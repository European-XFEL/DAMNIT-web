"""MyMdC Domain.

!!! warning Internal module

    This module should **not** directly expose any routes, it should **only** be used
    internally by other modules to interact with the MyMdC API.
"""

from typing import TYPE_CHECKING

from .bootstrap import bootstrap as bootstrap

if TYPE_CHECKING:
    from damnit_web.mymdc import clients

global CLIENT

CLIENT: "clients.MyMdCClientAsync" = None  # pyright: ignore[reportAssignmentType]
"""Global/singleton MyMdC client instance, configured by [`.bootstrap`]"""


__all__ = ["bootstrap"]
