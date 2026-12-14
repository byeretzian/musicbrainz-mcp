from __future__ import annotations

import pytest

from musicbrainz_mcp.client import MusicBrainzClient

BASE = "https://musicbrainz.org/ws/2"

RADIOHEAD_ID = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
WARP_ID = "46f0f4cd-8aab-4b33-b698-f459faf64190"
OK_COMPUTER_ID = "b1392450-e666-3926-a536-22c65f834433"

ARTIST_SEARCH = {
    "count": 2,
    "offset": 0,
    "artists": [
        {
            "id": RADIOHEAD_ID,
            "type": "Group",
            "score": 100,
            "name": "Radiohead",
            "sort-name": "Radiohead",
            "country": "GB",
            "area": {"name": "United Kingdom"},
            "life-span": {"begin": "1991", "ended": None},
            "tags": [
                {"count": 3, "name": "art rock"},
                {"count": 12, "name": "alternative rock"},
            ],
        },
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "score": 60,
            "name": "Radiohead Tribute",
            "disambiguation": "cover band",
        },
    ],
}

LABEL_SEARCH = {
    "count": 1,
    "labels": [
        {
            "id": WARP_ID,
            "type": "Original Production",
            "score": 100,
            "name": "Warp",
            "country": "GB",
            "area": {"name": "United Kingdom"},
            "label-code": 2070,
            "disambiguation": "UK electronic label",
            "life-span": {"begin": "1989", "ended": None},
        }
    ],
}

RELEASE_BROWSE = {
    "release-count": 3,
    "release-offset": 0,
    "releases": [
        {
            "id": "22222222-2222-2222-2222-222222222222",
            "title": "Kid A",
            "date": "2000-10-02",
            "country": "GB",
            "status": "Official",
            "release-group": {"primary-type": "Album"},
            "artist-credit": [{"name": "Radiohead", "joinphrase": ""}],
            "label-info": [{"catalog-number": "CDKIDA1", "label": {"name": "Parlophone"}}],
        },
        {
            "id": OK_COMPUTER_ID,
            "title": "OK Computer",
            "date": "1997-05-21",
            "country": "GB",
            "status": "Official",
            "release-group": {"primary-type": "Album"},
            "artist-credit": [{"name": "Radiohead", "joinphrase": ""}],
            "label-info": [{"catalog-number": None}],
        },
    ],
}

RELEASE_LOOKUP = {
    "id": OK_COMPUTER_ID,
    "title": "OK Computer",
    "date": "1997-05-21",
    "country": "GB",
    "status": "Official",
    "barcode": "724385522925",
    "artist-credit": [{"name": "Radiohead", "joinphrase": ""}],
    "release-group": {"id": "33333333-3333-3333-3333-333333333333", "primary-type": "Album"},
    "label-info": [
        {
            "catalog-number": "NODATA 02",
            "label": {"id": "44444444-4444-4444-4444-444444444444", "name": "Parlophone"},
        }
    ],
    "media": [
        {
            "position": 1,
            "format": "CD",
            "title": "",
            "tracks": [
                {
                    "position": 1,
                    "number": "1",
                    "title": "Airbag",
                    "length": 284000,
                    "recording": {"id": "55555555-5555-5555-5555-555555555555"},
                    "artist-credit": [{"name": "Radiohead", "joinphrase": ""}],
                },
                {
                    "position": 2,
                    "number": "2",
                    "title": "Paranoid Android",
                    "length": 383000,
                    "recording": {"id": "66666666-6666-6666-6666-666666666666"},
                },
            ],
        }
    ],
}


def make_client(**kwargs) -> MusicBrainzClient:
    """A client with no rate-limit spacing and no retry delay, for fast tests."""
    defaults = {"user_agent": "test-suite/1.0 ( test@example.com )", "min_interval": 0}
    defaults["retry_backoff"] = 0
    return MusicBrainzClient(**{**defaults, **kwargs})


@pytest.fixture
def anyio_backend():
    return "asyncio"
