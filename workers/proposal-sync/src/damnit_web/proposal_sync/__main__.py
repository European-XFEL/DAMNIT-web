"""Keep the proposals that have a DAMNIT folder, and their MyMdC details, in
`proposals.sqlite`. Run as `python -m damnit_web.proposal_sync`."""

import asyncio
import logging

import structlog
from damnit_web.databases import proposals
from damnit_web.mymdc.clients import MyMdCAuth, MyMdCClientAsync
from structlog import get_logger

from .settings import Settings
from .sync import run_passes

logger = get_logger()

# 10 requests a minute, 40 with the comment sync's 30: under MyMdC's limit of about
# 49 a minute from one host.
MYMDC_REQUEST_GAP = 6  # s


def main():
    settings = Settings()  # pyright: ignore[reportCallIssue]  # read from the environment
    _configure_logging(settings.log_level)
    asyncio.run(_sync(settings))


def _configure_logging(level: str) -> None:
    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelNamesMapping()[level.upper()]
        )
    )


async def _sync(settings: Settings) -> None:
    if settings.is_local:
        await logger.ainfo("Local mode has no MyMdC, so the proposal sync idles")
        # An exit would only make compose's restart policy start it again.
        await asyncio.Event().wait()
        return

    if settings.mymdc is None:
        # The API runs on its MyMdC mock then, which the sync cannot hold open.
        await logger.awarning(
            "MyMdC's settings, DW_API_MYMDC__*, are not set, so the proposal sync idles"
        )
        await asyncio.Event().wait()
        return

    await proposals.migrate(settings.proposals_db_path)
    auth = MyMdCAuth.model_validate(settings.mymdc.model_dump())
    engine = await proposals.create_engine(settings.proposals_db_path)
    try:
        sessions = await proposals.create_sessionmaker(engine)
        async with MyMdCClientAsync(auth, MYMDC_REQUEST_GAP) as mymdc:
            await run_passes(settings.data_root, mymdc, sessions)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    main()
