from musicbrainz_mcp.models import (
    ArtistMatch,
    ReleaseDetail,
    ReleaseSummary,
    format_artist_credit,
    format_duration,
)

from .conftest import ARTIST_SEARCH, RELEASE_BROWSE, RELEASE_LOOKUP


def test_format_duration():
    assert format_duration(None) is None
    assert format_duration(284000) == "4:44"
    assert format_duration(59_600) == "1:00"
    assert format_duration(3_725_000) == "1:02:05"


def test_format_artist_credit_joins_phrases():
    credits = [
        {"name": "Jay-Z", "joinphrase": " & "},
        {"name": "Kanye West", "joinphrase": ""},
    ]
    assert format_artist_credit(credits) == "Jay-Z & Kanye West"
    assert format_artist_credit(None) is None


def test_artist_from_api_flattens_and_orders_tags():
    artist = ArtistMatch.from_api(ARTIST_SEARCH["artists"][0])
    assert artist.name == "Radiohead"
    assert artist.begin == "1991"
    assert artist.area == "United Kingdom"
    assert artist.tags == ["alternative rock", "art rock"]


def test_artist_from_api_tolerates_sparse_data():
    artist = ArtistMatch.from_api(ARTIST_SEARCH["artists"][1])
    assert artist.disambiguation == "cover band"
    assert artist.country is None
    assert artist.tags == []


def test_release_summary_skips_missing_catalog_numbers():
    first, second = (ReleaseSummary.from_api(r) for r in RELEASE_BROWSE["releases"])
    assert first.catalog_numbers == ["CDKIDA1"]
    assert first.primary_type == "Album"
    assert second.catalog_numbers == []


def test_release_detail_tracklist_and_totals():
    release = ReleaseDetail.from_api(RELEASE_LOOKUP)
    assert release.track_count == 2
    assert [t.title for t in release.media[0].tracks] == ["Airbag", "Paranoid Android"]
    assert release.media[0].tracks[1].duration == "6:23"
    assert release.media[0].title is None
    assert release.total_duration == "11:07"
    assert release.labels[0].catalog_number == "NODATA 02"
    assert release.url.endswith(RELEASE_LOOKUP["id"])
