"""Async MyMdC Clients."""

import datetime as dt
import time
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

import anyio
import httpx
import orjson
import yaml
from anyio import Path as APath
from async_lru import alru_cache
from pydantic import PrivateAttr
from structlog import get_logger

from . import models, ports
from .settings import MyMdCClientSettings, MyMdCHTTPSettings, MyMdCMockSettings

logger = get_logger()


class MyMdCAuth(httpx.Auth, MyMdCHTTPSettings):
    """MyMdC Authentication for HTTPX Async Client.

    !!! note

        I've copy-pasted this code across a few different projects, when/if an async
        HTTPX MyMdC client package is created this can be removed and replaced with
        calls to that.
    """

    # A factory, since pydantic deep-copies a plain private default per instance
    _token_lock: anyio.Lock = PrivateAttr(default_factory=anyio.Lock)
    _token_requests: int = 0
    _token_error: Exception | None = None

    def _stored_token(self):
        expired = self._expires_at <= dt.datetime.now(tz=dt.UTC)
        if self._access_token and not expired:
            return self._access_token

        return None

    async def acquire_token(self):
        """Acquires a new token if none is stored or if the existing token expired,
        otherwise reuses the existing token. Callers that find no token wait for one
        token request, and share its token or its error.

        Token data stored under `._access_token` and `._expires_at`.
        """
        if token := self._stored_token():
            logger.debug("Reusing existing MyMdC token", expires_at=self._expires_at)
            return token

        requests_seen = self._token_requests
        async with self._token_lock:
            if token := self._stored_token():
                return token

            # Shared, not retried: n waiters retrying in turn would wait n timeouts
            if self._token_requests != requests_seen and self._token_error:
                raise self._token_error

            self._token_requests += 1
            self._token_error = None
            try:
                return await self._request_token()
            except Exception as error:
                self._token_error = error
                raise

    async def _request_token(self):
        logger.info(
            "Requesting new MyMdC token",
            access_token_none=not self._access_token,
            expires_at=self._expires_at,
        )

        async with httpx.AsyncClient() as client:
            data = {
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret.get_secret_value(),
            }

            if self.scope:
                data["scope"] = self.scope

            response = await client.post(str(self.token_url), data=data)

        data = response.json()

        if any(k not in data for k in ["access_token", "expires_in"]):
            logger.critical(
                "Response from MyMdC missing required fields, check webservice "
                "`user-id` and `user-secret`.",
                response=response.text,
                status_code=response.status_code,
            )
            msg = "Invalid response from MyMdC"
            raise ValueError(msg)  # TODO: custom exception, frontend feedback

        expires_in = dt.timedelta(seconds=data["expires_in"])
        self._access_token = data["access_token"]
        self._expires_at = dt.datetime.now(tz=dt.UTC) + expires_in

        logger.info("Acquired new MyMdC token", expires_at=self._expires_at)
        return self._access_token

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, Any]:
        """Fetches bearer token (if required) and adds required authorization headers to
        the request.

        Yields:
            AsyncGenerator[httpx.Request, Any]: yields `request` with additional headers
        """
        bearer_token = await self.acquire_token()

        request.headers["Authorization"] = f"Bearer {bearer_token}"
        request.headers["accept"] = "application/json; version=1"
        request.headers["X-User-Email"] = self.email

        yield request


class MyMdCClientAsync(httpx.AsyncClient, ports.MyMdCPort):
    """Client for the MyMdC API, its API requests at least `request_interval` s apart.
    A token request takes the slot of the request that asked for it. A request waits
    for its slot outside httpx's timeout, so the last of n queued requests starts
    about n intervals after the first."""

    def __init__(self, auth: MyMdCAuth, request_interval: float = 0) -> None:
        logger.debug("Creating MyMdC client", auth=auth)

        api_url = str(auth.base_url).rstrip("/") + "/api/"
        self._mymdc_auth = auth
        self._request_interval = request_interval
        self._last_start = -request_interval
        self._lock = anyio.Lock()

        super().__init__(auth=auth, base_url=api_url)
        self.allow_writes = auth.allow_writes

    async def send(self, request: httpx.Request, **kwargs) -> httpx.Response:
        # httpx runs auth before its request hooks, so wait here and check the token
        # after the wait: it cannot expire while the request waits
        if self._request_interval > 0:
            async with self._lock:
                delay = self._last_start + self._request_interval - time.monotonic()
                if delay > 0:
                    await anyio.sleep(delay)

                # MyMdC counts a token request, failed or not, so it takes the slot.
                # Stamped after the sleep, so a waiter cancelled there holds no slot
                try:
                    await self._mymdc_auth.acquire_token()
                finally:
                    self._last_start = time.monotonic()

        return await super().send(request, **kwargs)

    async def _get_proposal_by_number(self, number: models.ProposalNumber):
        response = await self.get(f"proposals/by_number/{number}")
        response.raise_for_status()
        return response.json()

    async def _get_user_by_id(self, id: models.UserId):
        response = await self.get(f"users/{id}")
        response.raise_for_status()
        return response.json()

    async def _get_cycle_by_id(self, id: int):
        response = await self.get(f"instrument_cycles/{id}")
        response.raise_for_status()
        return response.json()

    async def _get_user_proposals(self, id: models.UserId):
        response = await self.get(f"users/{id}/proposals")
        response.raise_for_status()
        return response.json()

    async def _get_page(self, path: str, params: dict):
        response = await self.get(path, params=params)
        response.raise_for_status()
        return response.json(), int(response.headers.get("x-total-pages", 1))

    async def _put_run(self, run_id: int, body: dict):
        response = await self.put(f"runs/{run_id}", json=body)
        response.raise_for_status()


class MyMdCMockMissError(LookupError):
    """The cassette has no recording for the requested path."""


class MyMdCClientMock(MyMdCMockSettings, ports.MyMdCPort):
    """Mock MyMdC provider for testing and local development.

    Replays responses from the recorded, scrubbed cassette
    (`api/tests/mock/mymdc/mymdc.yaml`). The cassette is indexed by request path
    below MyMdC's `/api/`, with its query sorted, built with the same path strings
    as `MyMdCClientAsync` uses, so the mock and the real client cannot drift on URL
    shape. The recorder keeps no headers, so the mock counts a paged list's recorded
    pages.

    A saved run description lives on the instance, laid over the replayed run list.
    """

    # Port methods should be cached, which requires the class to be
    # hashable. Pydantic models are unhashable by default, which
    # means `self` cannot be hashed, breaking the cache decorators.
    # Since a single client is used for the application, the hash value
    # doesn't really matter, so this can just be set to id-derived hash
    __hash__ = object.__hash__

    _saved_runs: dict[int, dict] = PrivateAttr(default_factory=dict)

    @staticmethod
    @alru_cache(ttl=5)
    async def _index(file_path: str) -> dict[tuple[str, str], str]:
        # libyaml: the pure-Python loader blocks the event loop for about 94 ms here
        data = await APath(file_path).read_bytes()
        cassette = yaml.load(data, Loader=yaml.CSafeLoader)
        index = {}
        for interaction in cassette["interactions"]:
            request, response = interaction["request"], interaction["response"]
            if response["status"]["code"] != 200:
                continue

            uri = urlsplit(request["uri"])
            path = uri.path.split("/api/", 1)[-1]
            key = _replay_key(path, dict(parse_qsl(uri.query)))
            index[request["method"], key] = response["body"]["string"]

        return index

    async def _replay(self, path: str, params: dict | None = None):
        if self.cassette_file is None:
            msg = "MyMdC mock has no cassette file configured"
            raise MyMdCMockMissError(msg)

        index = await self._index(str(self.cassette_file))
        key = _replay_key(path, params or {})
        try:
            body = index["GET", key]
        except KeyError:
            msg = (
                f"MyMdC mock has no recording for GET {key}. Add the entity "
                "to api/tests/mock/mymdc/identity_map.py and re-record from the "
                "repo root: uv run --package damnit-api --group test python "
                "api/tests/mock/mymdc/record.py"
            )
            raise MyMdCMockMissError(msg) from None
        return orjson.loads(body)

    async def _get_proposal_by_number(self, number: models.ProposalNumber):
        return await self._replay(f"proposals/by_number/{number}")

    async def _get_user_by_id(self, id: models.UserId):
        return await self._replay(f"users/{id}")

    async def _get_cycle_by_id(self, id: int):
        return await self._replay(f"instrument_cycles/{id}")

    async def _get_user_proposals(self, id: models.UserId):
        return await self._replay(f"users/{id}/proposals")

    async def _get_page(self, path: str, params: dict):
        body = await self._replay(path, params)
        if isinstance(body, dict) and "runs" in body:
            body["runs"] = [
                {**run, **self._saved_runs.get(run["id"], {})} for run in body["runs"]
            ]

        return body, await self._count_pages(path, params)

    async def _count_pages(self, path: str, params: dict) -> int:
        """Count the recorded pages of a list, in place of `x-total-pages`."""
        index = await self._index(str(self.cassette_file))
        count = 1
        while ("GET", _replay_key(path, {**params, "page": count + 1})) in index:
            count += 1

        return count

    async def _recorded_run_ids(self) -> set[int]:
        if self.cassette_file is None:
            return set()

        index = await self._index(str(self.cassette_file))
        return {
            run["id"]
            for (method, key), body in index.items()
            if method == "GET" and key.split("?")[0].endswith("/runs")
            for run in orjson.loads(body)["runs"]
        }

    async def _put_run(self, run_id: int, body: dict):
        # Real MyMdC returns 404 for a run it does not hold, such as a run number
        if run_id not in await self._recorded_run_ids():
            msg = f"MyMdC mock has no recorded run {run_id}, so it was not saved"
            raise MyMdCMockMissError(msg)

        self._saved_runs[run_id] = {**body, "updated_at": dt.datetime.now(tz=dt.UTC)}


def _replay_key(path: str, params: dict) -> str:
    query = urlencode(sorted((key, str(value)) for key, value in params.items()))
    return f"{path}?{query}" if query else path


type MyMdCClient = MyMdCClientAsync | MyMdCClientMock


async def create_client(
    settings: MyMdCClientSettings, request_interval: float = 0
) -> MyMdCClient:
    """The HTTP client for credentials, or the mock for a cassette. `request_interval`,
    in seconds, goes to [`MyMdCClientAsync`], and the mock ignores it."""
    if isinstance(settings, MyMdCMockSettings):
        await logger.ainfo("Creating Mock MyMdC client")
        return MyMdCClientMock.model_validate(settings.model_dump())

    await logger.ainfo("Creating MyMdC client from credentials")
    auth = MyMdCAuth.model_validate(settings.model_dump())

    return MyMdCClientAsync(auth, request_interval)
