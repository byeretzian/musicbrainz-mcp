"""End-to-end tool tests: an in-memory MCP client talks to the server, HTTP is mocked."""

from __future__ import annotations

import httpx
import pytest
import respx
from mcp import Client

from musicbrainz_mcp.server import build_server

from .conftest import (
    ARTIST_SEARCH,
    BASE,
    LABEL_SEARCH,
    OK_COMPUTER_ID,
    RADIOHEAD_ID,
    RELEASE_BROWSE,
    RELEASE_LOOKUP,
    WARP_ID,
    make_client,
)

pytestmark = pytest.mark.anyio

EXPECTED_TOOLS = {
    "search_artist",
    "get_artist_releases",
    "search_label",
    "get_label_releases",
    "get_release",
}


@pytest.fixture
async def client():
    server = build_server(client_factory=make_client)
    async with Client(server, raise_exceptions=True) as c:
        yield c


async def test_lists_all_tools_with_descriptions_and_schemas(client):
    tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == EXPECTED_TOOLS
    for tool in tools.values():
        assert len(tool.description) > 80, tool.name
        assert tool.output_schema is not None, tool.name
        # ctx is injected by the SDK and must not leak into the schema.
        assert "ctx" not in tool.input_schema.get("properties", {})


async def test_limit_is_bounded_in_schema(client):
    tools = {t.name: t for t in (await client.list_tools()).tools}
    limit = tools["search_artist"].input_schema["properties"]["limit"]
    assert limit["maximum"] == 100
    assert limit["minimum"] == 1


@respx.mock
async def test_search_artist(client):
    respx.get(f"{BASE}/artist").mock(return_value=httpx.Response(200, json=ARTIST_SEARCH))
    result = await client.call_tool("search_artist", {"query": "Radiohead"})
    assert not result.is_error
    data = result.structured_content
    assert data["total"] == 2
    assert data["artists"][0]["id"] == RADIOHEAD_ID
    assert data["artists"][0]["type"] == "Group"


@respx.mock
async def test_get_artist_releases_sorted_and_paged(client):
    route = respx.get(f"{BASE}/release").mock(return_value=httpx.Response(200, json=RELEASE_BROWSE))
    result = await client.call_tool(
        "get_artist_releases",
        {"artist_id": RADIOHEAD_ID, "release_type": "album", "status": "official", "limit": 2},
    )
    assert not result.is_error
    data = result.structured_content
    assert [r["title"] for r in data["releases"]] == ["OK Computer", "Kid A"]
    assert data["total"] == 3
    assert data["next_offset"] == 2
    assert route.calls.last.request.url.params["artist"] == RADIOHEAD_ID


@respx.mock
async def test_last_page_has_no_next_offset(client):
    respx.get(f"{BASE}/release").mock(
        return_value=httpx.Response(200, json={**RELEASE_BROWSE, "release-count": 2})
    )
    result = await client.call_tool("get_artist_releases", {"artist_id": RADIOHEAD_ID})
    assert result.structured_content["next_offset"] is None


@respx.mock
async def test_search_label_and_label_releases(client):
    respx.get(f"{BASE}/label").mock(return_value=httpx.Response(200, json=LABEL_SEARCH))
    route = respx.get(f"{BASE}/release").mock(return_value=httpx.Response(200, json=RELEASE_BROWSE))

    labels = await client.call_tool("search_label", {"query": "Warp"})
    assert labels.structured_content["labels"][0]["label_code"] == 2070

    releases = await client.call_tool("get_label_releases", {"label_id": WARP_ID})
    assert not releases.is_error
    assert route.calls.last.request.url.params["label"] == WARP_ID
    assert releases.structured_content["releases"][1]["catalog_numbers"] == ["CDKIDA1"]


@respx.mock
async def test_get_release_tracklist(client):
    respx.get(f"{BASE}/release/{OK_COMPUTER_ID}").mock(
        return_value=httpx.Response(200, json=RELEASE_LOOKUP)
    )
    result = await client.call_tool("get_release", {"release_id": OK_COMPUTER_ID})
    assert not result.is_error
    data = result.structured_content
    assert data["track_count"] == 2
    assert data["media"][0]["tracks"][0]["title"] == "Airbag"
    assert data["media"][0]["tracks"][0]["duration"] == "4:44"


@respx.mock
async def test_not_found_becomes_tool_error(client):
    respx.get(f"{BASE}/release/{OK_COMPUTER_ID}").mock(return_value=httpx.Response(404))
    result = await client.call_tool("get_release", {"release_id": OK_COMPUTER_ID})
    assert result.is_error
    assert "search again by name" in result.content[0].text


async def test_name_instead_of_mbid_becomes_tool_error(client):
    result = await client.call_tool("get_release", {"release_id": "OK Computer"})
    assert result.is_error
    assert "not a MusicBrainz release ID" in result.content[0].text


@respx.mock
async def test_service_unavailable_becomes_tool_error(client):
    respx.get(f"{BASE}/artist").mock(return_value=httpx.Response(503))
    result = await client.call_tool("search_artist", {"query": "Radiohead"})
    assert result.is_error
    assert "503" in result.content[0].text


async def test_invalid_release_type_rejected_by_schema(client):
    result = await client.call_tool(
        "get_artist_releases", {"artist_id": RADIOHEAD_ID, "release_type": "mixtape"}
    )
    assert result.is_error
