from asyncio import TaskGroup
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, WebSocket, status
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from ._logging import RequestLoggingMiddleware, get_logger
from .shared import errors

logger = get_logger()

# Known paths are redirected to the login page and
# then back after successful authentication.
KNOWN_PATHS = ["/graphql"]


async def base_exception_handler(request: Request, exc: errors.DamnitWebError):  # ruff: ignore[unused-async]  # async first
    status_code = exc.code or status.HTTP_500_INTERNAL_SERVER_ERROR

    content: dict[str, str | int | dict] = {
        "message": exc.message,
        "status_code": status_code,
    }

    if exc.details:
        content["details"] = exc.details

    if exc.request_id:
        content["request_id"] = exc.request_id

    return JSONResponse(
        status_code=status_code,
        content=content,
    )


async def unauthenticated_handler(
    conn: Request | WebSocket, exc: errors.UnauthenticatedError
):
    if isinstance(conn, WebSocket):
        # Refusing the handshake reaches the browser as 1006, which graphql-ws
        # retries. A 4401 close after accepting a protocol it offered is final.
        offered = conn.scope.get("subprotocols", [])
        await conn.accept(subprotocol=offered[0] if offered else None)
        await conn.close(code=4401, reason="Unauthorized")
        await logger.ainfo(
            "Closed a websocket with no login", path=conn.url.path, reason=exc.message
        )
        return None

    return await base_exception_handler(conn, exc)


def create_app():
    from damnit_web.databases import views

    from . import _db, _logging, _mymdc, auth, contextfile, metadata
    from .runs import preview_pool
    from .shared import gql
    from .shared.settings import settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        _logging.configure()

        await logger.ainfo("Starting application lifespan", version=settings.version)

        bootstraps = [_mymdc.bootstrap, auth.bootstrap, _db.bootstrap]
        async with TaskGroup() as tg:
            for bs in bootstraps:
                tg.create_task(bs(settings))

        if settings.is_local:
            app.router.include_router(auth.noauth_router)
        else:
            app.router.include_router(auth.router)
        app.router.include_router(metadata.router)
        app.router.include_router(contextfile.router)
        app.router.include_router(gql.get_gql_app(), prefix="/graphql")

        app.state.preview_pool = preview_pool.PreviewPool(preview_pool.new_process_pool)
        try:
            async with views.open_engine(settings.views_db_path) as views_db:
                yield {
                    "views_db": views_db,
                    "views_read_only": settings.views_read_only,
                }
        finally:
            await app.state.preview_pool.shutdown()

    swagger_oauth = (
        None
        if settings.auth is None
        else {
            "usePkceWithAuthorizationCodeGrant": True,
            "clientId": settings.auth.client_id,
        }
    )
    app = FastAPI(
        lifespan=lifespan,
        swagger_ui_init_oauth=swagger_oauth,
        version=settings.version,
    )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):  # ruff: ignore[unused-async]  # async first
        request_path = request.url.path
        if (
            not settings.is_local
            and exc.status_code == status.HTTP_401_UNAUTHORIZED
            and request_path in KNOWN_PATHS
        ):
            return RedirectResponse(url=f"/oauth/login?redirect_uri={request_path}")
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )

    app.exception_handler(errors.DamnitWebError)(base_exception_handler)
    app.exception_handler(errors.UnauthenticatedError)(unauthenticated_handler)

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret.get_secret_value(),  # pyright: ignore[reportOptionalMemberAccess]
    )

    app.add_middleware(RequestLoggingMiddleware)

    # Level 1 takes a third less time than the default 9, and a base64 preview
    # comes out within 2% of its size.
    app.add_middleware(GZipMiddleware, compresslevel=1)

    try:
        from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

        app.add_middleware(
            ProxyHeadersMiddleware, trusted_hosts=["localhost", "127.0.0.1"]
        )
    except Exception:
        logger.warning("Could not add proxy headers middleware")

    return app


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser(description="DAMNIT Web API Server")
    parser.add_argument("--path", type=str, help="Path to amore/damnit directory")
    args = parser.parse_args()

    if args.path:
        from pathlib import Path

        path = Path(args.path)
        if not path.is_dir():
            parser.error(f"'{args.path}' does not exist or is not a directory")

        missing = [
            name
            for name in ("runs.sqlite", "context.py", "extracted_data")
            if not (path / name).exists()
        ]
        if missing:
            parser.error(
                f"'{args.path}' is not a valid DAMNIT directory"
                f" (missing: {', '.join(missing)})"
            )

        os.environ["DW_API_DAMNIT_PATH"] = args.path

    import uvicorn

    from . import _logging
    from .shared.settings import settings

    _logging.configure()

    logger.debug("Settings", **settings.model_dump())

    logger.info("Starting uvicorn with settings", **settings.uvicorn.model_dump())

    uvicorn.run(
        "damnit_api.main:create_app",
        **settings.uvicorn.model_dump(),
    )
