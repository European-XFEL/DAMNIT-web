import asyncio
import inspect
import json
import time
from itertools import pairwise

import httpx
import pytest
from damnit_web.mymdc.clients import MyMdCAuth, MyMdCClientAsync
from damnit_web.mymdc.ports import MyMdCWritesOffError

TOKEN_URL = "https://mymdc.test/oauth/token"  # ruff: ignore[hardcoded-password-string]  # a URL, not a secret


@pytest.fixture
def request_starts(monkeypatch):
    """When each MyMdC API request reached the network, the token request left out."""
    starts = []

    async def respond(_transport, request):  # ruff: ignore[unused-async]  # stands in for an async method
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


@pytest.fixture
def answering_client(auth, monkeypatch):
    """Make `answer(request)` the MyMdC an HTTP client reads, past the token request."""

    def connect(answer, *, allow_writes=False):
        async def respond(_transport, request):
            if str(request.url) == TOKEN_URL:
                return httpx.Response(
                    200, json={"access_token": "t", "expires_in": 3600}
                )

            response = answer(request)
            return await response if inspect.isawaitable(response) else response

        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
        auth.allow_writes = allow_writes

        return MyMdCClientAsync(auth)

    return connect


def run(number):
    return {
        "id": 245000 + number,
        "run_number": number,
        "sample_id": 1,
        "experiment_id": 2,
        "updated_at": "2024-05-30T06:03:25.000+02:00",
    }


@pytest.mark.asyncio
async def test_requests_start_at_least_the_interval_apart(auth, request_starts):
    async with MyMdCClientAsync(auth, request_interval=0.2) as client:
        await asyncio.gather(*(client.get(f"users/{user}") for user in (1, 2, 3)))

    assert len(request_starts) == 3
    assert all(later - earlier >= 0.2 for earlier, later in pairwise(request_starts))


@pytest.mark.asyncio
async def test_cancelled_requests_do_not_delay_the_next_one(auth, request_starts):
    async with MyMdCClientAsync(auth, request_interval=0.2) as client:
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

    async def respond(_transport, request):  # ruff: ignore[unused-async]  # stands in for an async method
        if str(request.url) == TOKEN_URL:
            token = next(tokens)
            return httpx.Response(200, json={"access_token": token, "expires_in": 0.1})

        sent_with.append(request.headers["Authorization"])

        return httpx.Response(200, json={})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    async with MyMdCClientAsync(auth, request_interval=0.2) as client:
        await client.get("users/1")
        await client.get("users/2")

    assert sent_with == ["Bearer first", "Bearer second"]


@pytest.mark.asyncio
async def test_requests_on_a_cold_client_share_one_token_request(auth, monkeypatch):
    token_requests = []

    async def respond(_transport, request):
        if str(request.url) == TOKEN_URL:
            token_requests.append(request)
            await asyncio.sleep(0.05)
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})

        return httpx.Response(200, json={})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    async with MyMdCClientAsync(auth) as client:
        await asyncio.gather(*(client.get(f"users/{user}") for user in range(1, 6)))

    assert len(token_requests) == 1


@pytest.mark.asyncio
async def test_requests_waiting_on_a_failed_token_request_share_its_error(
    auth, monkeypatch
):
    token_requests = []

    async def respond(_transport, request):
        assert str(request.url) == TOKEN_URL
        token_requests.append(request)
        await asyncio.sleep(0.05)
        msg = "MyMdC did not answer"
        raise httpx.ConnectTimeout(msg, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    async with MyMdCClientAsync(auth) as client:
        results = await asyncio.gather(
            *(client.get(f"users/{user}") for user in range(1, 6)),
            return_exceptions=True,
        )

    assert [type(result) for result in results] == [httpx.ConnectTimeout] * 5
    assert len(token_requests) == 1


@pytest.mark.asyncio
async def test_a_request_after_a_failed_token_request_asks_again(auth, monkeypatch):
    token_requests = []

    async def respond(_transport, request):  # ruff: ignore[unused-async]  # stands in for an async method
        assert str(request.url) == TOKEN_URL
        token_requests.append(request)
        msg = "MyMdC did not answer"
        raise httpx.ConnectTimeout(msg, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    async with MyMdCClientAsync(auth) as client:
        with pytest.raises(httpx.ConnectTimeout, match="MyMdC did not answer"):
            await client.get("users/1")
        with pytest.raises(httpx.ConnectTimeout, match="MyMdC did not answer"):
            await client.get("users/2")

    assert len(token_requests) == 2


@pytest.mark.asyncio
async def test_a_failed_token_request_takes_its_request_slot(auth, monkeypatch):
    token_request_starts = []

    async def respond(_transport, request):  # ruff: ignore[unused-async]  # stands in for an async method
        assert str(request.url) == TOKEN_URL
        token_request_starts.append(time.monotonic())
        return httpx.Response(401, json={"error": "invalid_client"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    async with MyMdCClientAsync(auth, request_interval=0.2) as client:
        with pytest.raises(ValueError, match="Invalid response from MyMdC"):
            await client.get("users/1")
        with pytest.raises(ValueError, match="Invalid response from MyMdC"):
            await client.get("users/2")

    assert len(token_request_starts) == 2
    assert token_request_starts[1] - token_request_starts[0] >= 0.2


@pytest.mark.asyncio
async def test_a_run_list_of_two_pages_reads_both(answering_client):
    def answer(request):
        page = int(request.url.params["page"])
        runs = [run(1), run(2)] if page == 1 else [run(3)]
        return httpx.Response(
            200, json={"proposal": {}, "runs": runs}, headers={"x-total-pages": "2"}
        )

    async with answering_client(answer) as client:
        runs = await client.get_runs(6996)

    assert [r.run_number for r in runs] == [1, 2, 3]


@pytest.mark.asyncio
async def test_a_failed_page_cancels_the_pages_still_being_read(answering_client):
    cancelled = []

    async def answer(request):
        page = int(request.url.params["page"])
        if page == 2:
            return httpx.Response(503)
        if page == 3:
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.append(page)
                raise

        return httpx.Response(
            200, json={"proposal": {}, "runs": [run(1)]}, headers={"x-total-pages": "3"}
        )

    async with answering_client(answer) as client:
        with pytest.raises(httpx.HTTPStatusError, match="503"):
            await client.get_runs(6996)

    assert cancelled == [3]


@pytest.mark.asyncio
async def test_a_saved_description_is_put_alone_on_the_run(answering_client):
    requests = []

    def answer(request):
        requests.append(request)
        return httpx.Response(200, json={"id": 245259})

    async with answering_client(answer, allow_writes=True) as client:
        await client.save_run_description(245259, "beam lost")

    [request] = requests
    assert (request.method, request.url.path) == ("PUT", "/api/runs/245259")
    assert json.loads(request.content) == {"description": "beam lost"}


@pytest.mark.asyncio
async def test_a_save_is_refused_before_any_request_while_writes_are_off(
    answering_client,
):
    def answer(request):
        pytest.fail(f"MyMdC was called: {request.method} {request.url}")

    async with answering_client(answer) as client:
        with pytest.raises(MyMdCWritesOffError, match="run 245259 was not saved"):
            await client.save_run_description(245259, "beam lost")
