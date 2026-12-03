import asyncio
import multiprocessing
from collections.abc import Callable
from concurrent.futures import Executor, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import structlog
from strawberry.dataloader import DataLoader

from .. import _logging, get_logger
from ..shared import settings as settings_module
from ..shared.settings import Settings
from .preview import get_preview_data, read_preview, read_preview_type

PREVIEW_WORKERS = 4

logger = get_logger()


def _init_worker(parent_settings: Settings) -> None:
    """Give a worker process the settings and logging of the API that started it.

    Every caller imports `settings` at call time, so replacing the module's
    attribute reaches them.
    """
    settings_module.settings = parent_settings
    _logging.configure()


def _read_in_log_context(read, log_context, proposal, run_id, variable):
    """Run `read` under the request's log context, which a worker does not inherit."""
    with structlog.contextvars.bound_contextvars(**log_context):
        return read(proposal, run_id, variable)


def new_process_pool() -> Executor:
    # `fork` would copy a multi-threaded parent, which Python warns can deadlock.
    return ProcessPoolExecutor(
        PREVIEW_WORKERS,
        mp_context=multiprocessing.get_context("forkserver"),
        initializer=_init_worker,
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
        """Return `get_preview_data(proposal, run_id, variable)` from a worker."""
        return await self._run(get_preview_data, proposal, run_id, variable)

    async def read_preview(self, proposal, run_id, variable, *, full):
        """Return `read_preview(...)` from a worker, or `read_preview_type(...)`."""
        read = read_preview if full else read_preview_type
        return await self._run(read, proposal, run_id, variable)

    async def _run(self, read, proposal, run_id, variable):
        """Return `read(proposal, run_id, variable)` from a worker.

        A worker that dies, such as one killed for memory, fails every read in
        flight. The first of them starts a new process pool for the reads after it.
        """
        executor = self._executor
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(
                executor,
                _read_in_log_context,
                read,
                structlog.contextvars.get_contextvars(),
                proposal,
                run_id,
                variable,
            )
        except BrokenProcessPool:
            if self._executor is executor:
                executor.shutdown(wait=False, cancel_futures=True)
                self._executor = self._new_executor()
                # After the swap: the await lets a second failed read in.
                await logger.awarning("Preview process pool broke, started a new one")
            raise

    async def shutdown(self) -> None:
        await asyncio.to_thread(self._executor.shutdown, cancel_futures=True)


def new_preview_loader(pool: PreviewPool) -> DataLoader:
    """Return the request's loader of `Cell.preview`.

    A key is `(database, run_id, variable, full)`, where `run_id` is a
    `(proposal, run)` pair and `full` asks for the data and not only the
    header. A read that raises fails its key alone.
    It caches nothing: a websocket's context lasts its connection, through many
    recomputes of one preview.
    """

    async def load(keys):
        return await asyncio.gather(
            *(
                pool.read_preview(database, run_id, variable, full=full)
                for database, run_id, variable, full in keys
            ),
            return_exceptions=True,
        )

    return DataLoader(load_fn=load, cache=False)
