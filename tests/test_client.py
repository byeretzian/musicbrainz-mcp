from __future__ import annotations

import time

import httpx
import pytest
import respx

from musicbrainz_mcp.client import (
    InvalidRequestError,
    NotFoundError,
    RequestTimeoutError,
    ServiceUnavailableError,
    validate_mbid,
)

from .conftest import ARTIST_SEARCH, BASE, OK_COMPUTER_ID, RADIOHEAD_ID, make_client

pytestmark = pytest.mark.anyio


@respx.mock
async def test_sends_user_agent_and_json_format():
    route = respx.get(f"{BASE}/artist").mock(return_value=httpx.Response(200, json=ARTIST_SEARCH))
    async with make_client(user_agent="MyApp/2.0 ( me@example.com )") as client:
        await client.search("artist", "Radiohead", limit=5)

    request = route.calls.last.request
    assert request.headers["User-Agent"] == "MyApp/2.0 ( me@example.com )"
    assert request.url.params["fmt"] == "json"
    assert request.url.params["query"] == "Radiohead"
    assert request.url.params["limit"] == "5"


@respx.mock
async def test_404_raises_not_found_with_guidance():
    respx.get(f"{BASE}/release/{OK_COMPUTER_ID}").mock(
        return_value=httpx.Response(404, json={"error": "Not Found"})
    )
    async with make_client() as client:
        with pytest.raises(NotFoundError, match="search again by name"):
            await client.lookup_release(OK_COMPUTER_ID)


@respx.mock
async def test_503_is_retried_then_succeeds():
    route = respx.get(f"{BASE}/artist").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=ARTIST_SEARCH)]
    )
    async with make_client() as client:
        data = await client.search("artist", "Radiohead", limit=5)
    assert route.call_count == 2
    assert data["count"] == 2


@respx.mock
async def test_503_after_retries_raises_service_unavailable():
    route = respx.get(f"{BASE}/artist").mock(return_value=httpx.Response(503))
    async with make_client(max_retries=2) as client:
        with pytest.raises(ServiceUnavailableError, match="rate limiting"):
            await client.search("artist", "Radiohead", limit=5)
    assert route.call_count == 3


@respx.mock
async def test_timeout_raises_friendly_error():
    respx.get(f"{BASE}/artist").mock(side_effect=httpx.ReadTimeout("slow"))
    async with make_client() as client:
        with pytest.raises(RequestTimeoutError, match="did not respond in time"):
            await client.search("artist", "Radiohead", limit=5)


@respx.mock
async def test_connection_error_raises_service_unavailable():
    respx.get(f"{BASE}/artist").mock(side_effect=httpx.ConnectError("dns"))
    async with make_client() as client:
        with pytest.raises(ServiceUnavailableError, match="Could not reach"):
            await client.search("artist", "Radiohead", limit=5)


@respx.mock
async def test_400_surfaces_api_message():
    respx.get(f"{BASE}/artist").mock(
        return_value=httpx.Response(400, json={"error": "Invalid query syntax"})
    )
    async with make_client() as client:
        with pytest.raises(InvalidRequestError, match="Invalid query syntax"):
            await client.search("artist", "AND OR", limit=5)


async def test_invalid_mbid_rejected_before_any_request():
    async with make_client() as client:
        with pytest.raises(InvalidRequestError, match="search tool"):
            await client.lookup_release("OK Computer")


async def test_empty_query_rejected():
    async with make_client() as client:
        with pytest.raises(InvalidRequestError, match="empty"):
            await client.search("artist", "   ", limit=5)


def test_validate_mbid_normalises_case_and_whitespace():
    assert validate_mbid(f"  {RADIOHEAD_ID.upper()} ", "artist") == RADIOHEAD_ID


@respx.mock
async def test_browse_releases_builds_filters():
    route = respx.get(f"{BASE}/release").mock(
        return_value=httpx.Response(200, json={"releases": [], "release-count": 0})
    )
    async with make_client() as client:
        await client.browse_releases(
            artist=RADIOHEAD_ID, release_type="album", status="official", limit=10, offset=20
        )
    params = route.calls.last.request.url.params
    assert params["artist"] == RADIOHEAD_ID
    assert params["type"] == "album"
    assert params["status"] == "official"
    assert params["offset"] == "20"
    assert "release-groups" in params["inc"]


@respx.mock
async def test_rate_limiter_spaces_requests():
    respx.get(f"{BASE}/artist").mock(return_value=httpx.Response(200, json=ARTIST_SEARCH))
    interval = 0.2
    async with make_client(min_interval=interval) as client:
        start = time.monotonic()
        for _ in range(3):
            await client.search("artist", "Radiohead", limit=1)
        elapsed = time.monotonic() - start
    # Three requests need two gaps.
    assert elapsed >= 2 * interval * 0.95


@respx.mock
async def test_rate_limiter_serialises_concurrent_requests():
    import anyio

    respx.get(f"{BASE}/artist").mock(return_value=httpx.Response(200, json=ARTIST_SEARCH))
    interval = 0.15
    async with make_client(min_interval=interval) as client:
        start = time.monotonic()
        async with anyio.create_task_group() as tg:
            for _ in range(4):
                tg.start_soon(client.search, "artist", "Radiohead", 1)
        elapsed = time.monotonic() - start
    assert elapsed >= 3 * interval * 0.95
