"""Smoke tests against the real MusicBrainz API. Opt-in: `uv run pytest -m live`.

Uses the real 1 req/s rate limit, so this takes a few seconds.
"""

from __future__ import annotations

import pytest
from mcp import Client

from musicbrainz_mcp.client import MusicBrainzClient
from musicbrainz_mcp.server import build_server

pytestmark = [pytest.mark.live, pytest.mark.anyio]

UA = "musicbrainz-mcp-tests/0.1.0 ( https://github.com/byeretzian/musicbrainz-mcp )"


@pytest.fixture
async def client():
    async with Client(build_server(lambda: MusicBrainzClient(UA)), raise_exceptions=True) as c:
        yield c


async def test_artist_to_tracklist_round_trip(client):
    artists = await client.call_tool("search_artist", {"query": "Radiohead", "limit": 1})
    artist = artists.structured_content["artists"][0]
    assert artist["name"] == "Radiohead"

    releases = await client.call_tool(
        "get_artist_releases",
        {"artist_id": artist["id"], "release_type": "album", "status": "official", "limit": 100},
    )
    assert not releases.is_error, releases.content
    titles = {r["title"] for r in releases.structured_content["releases"]}
    assert "OK Computer" in titles

    ok_computer = next(
        r for r in releases.structured_content["releases"] if r["title"] == "OK Computer"
    )
    detail = await client.call_tool("get_release", {"release_id": ok_computer["id"]})
    assert not detail.is_error, detail.content
    tracks = [t["title"] for m in detail.structured_content["media"] for t in m["tracks"]]
    assert "Paranoid Android" in tracks


async def test_label_round_trip(client):
    labels = await client.call_tool("search_label", {"query": "Warp", "limit": 3})
    warp = next(lbl for lbl in labels.structured_content["labels"] if lbl["country"] == "GB")
    releases = await client.call_tool("get_label_releases", {"label_id": warp["id"], "limit": 5})
    assert not releases.is_error, releases.content
    assert releases.structured_content["total"] > 100
