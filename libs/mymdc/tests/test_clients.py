import asyncio
import time
from itertools import pairwise

import httpx
import pytest
from damnit_web.mymdc.clients import MyMdCAuth, MyMdCClientAsync

TOKEN_URL = "https://mymdc.test/oauth/token"  # noqa: S105  # a URL, not a secret


@pytest.fixture
def request_starts(monkeypatch):
    """When each MyMdC API request reached the network, the token request left out."""
    starts = []

    async def respond(_transport, request):  # noqa: RUF029  # stands in for an async method
        if str(request.url) == TOKEN_URL:
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})

        starts.append(time.monotonic())

        return httpx.Response(200, json={})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    return starts


@pytest.fixture
def auth():
    return MyMdCAuth.model_validate({
        "client_id": "damnit-web",
        "client_secret": "secret",
        "email": "damnit@example.org",
        "token_url": TOKEN_URL,
        "base_url": "https://mymdc.test/",
    })


@pytest.mark.asyncio
async def test_requests_start_at_least_the_gap_apart(auth, request_starts):
    async with MyMdCClientAsync(auth, request_gap=0.2) as client:
        await asyncio.gather(*(client.get(f"users/{user}") for user in (1, 2, 3)))

    assert len(request_starts) == 3
    assert all(later - earlier >= 0.2 for earlier, later in pairwise(request_starts))


@pytest.mark.asyncio
async def test_cancelled_requests_do_not_delay_the_next_one(auth, request_starts):
    async with MyMdCClientAsync(auth, request_gap=0.2) as client:
        await client.get("users/1")
        waiting = [
            asyncio.create_task(client.get(f"users/{user}")) for user in range(2, 12)
        ]
        await asyncio.sleep(0.05)
        for task in waiting:
            task.cancel()
        await asyncio.gather(*waiting, return_exceptions=True)

        await client.get("users/12")

    assert len(request_starts) == 2
    assert request_starts[1] - request_starts[0] < 1.0


@pytest.mark.asyncio
async def test_a_token_that_expires_during_the_wait_is_renewed(auth, monkeypatch):
    tokens = iter(["first", "second"])
    sent_with = []

    async def respond(_transport, request):  # noqa: RUF029  # stands in for an async method
        if str(request.url) == TOKEN_URL:
            token = next(tokens)
            return httpx.Response(200, json={"access_token": token, "expires_in": 0.1})

        sent_with.append(request.headers["Authorization"])

        return httpx.Response(200, json={})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    async with MyMdCClientAsync(auth, request_gap=0.2) as client:
        await client.get("users/1")
        await client.get("users/2")

    assert sent_with == ["Bearer first", "Bearer second"]
