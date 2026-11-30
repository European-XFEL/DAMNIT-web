import asyncio
import multiprocessing
from collections.abc import Callable
from concurrent.futures import Executor, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from .. import _logging, get_logger
from ..shared import settings as settings_module
from ..shared.settings import Settings
from .preview import get_preview_data

PREVIEW_WORKERS = 4

logger = get_logger()


def init_preview_worker(parent_settings: Settings) -> None:
    """Give a worker process the settings and logging of the API that started it.

    Every caller imports `settings` at call time, so replacing the module's
    attribute reaches them.
    """
    settings_module.settings = parent_settings
    _logging.configure(
        level=parent_settings.log_level,
        debug=parent_settings.debug,
        add_call_site_parameters=True,
    )


def new_process_pool() -> Executor:
    # `fork` would copy a multi-threaded parent, which Python warns can deadlock.
    return ProcessPoolExecutor(
        PREVIEW_WORKERS,
        mp_context=multiprocessing.get_context("forkserver"),
        initializer=init_preview_worker,
        initargs=(settings_module.settings,),
    )


class PreviewPool:
    """Read previews off the event loop, so other requests do not wait for them.

    Every user's previews share the pool's queue, so a long one delays the rest.
    A worker reads `runs.sqlite` in a process of its own, so no read takes the
    proposal's database lock.
    """

    def __init__(self, new_executor: Callable[[], Executor]):
        self._new_executor = new_executor
        self._executor = new_executor()

    async def read(self, proposal, run_id, variable):
        """Return `get_preview_data(proposal, run_id, variable)` from a worker.

        A worker that dies, such as one killed for memory, fails every read in
        flight. The first of them starts a new pool for the reads after it.
        """
        executor = self._executor
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(
                executor, get_preview_data, proposal, run_id, variable
            )
        except BrokenProcessPool:
            if self._executor is executor:
                executor.shutdown(wait=False, cancel_futures=True)
                self._executor = self._new_executor()
                # After the swap: the await lets a second failed read in.
                await logger.awarning("Preview pool broke, started a new one")
            raise

    def shutdown(self) -> None:
        self._executor.shutdown(cancel_futures=True)
