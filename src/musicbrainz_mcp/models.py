"""Pydantic models returned by the MCP tools.

MusicBrainz JSON uses kebab-case keys and deeply nested objects. These models flatten it
into what an LLM actually needs, and each has a ``from_api`` constructor that does the
mapping in one place.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


def format_artist_credit(credits: list[dict[str, Any]] | None) -> str | None:
    """Join a MusicBrainz artist-credit list into one display string, e.g. 'Jay-Z & Kanye West'."""
    if not credits:
        return None
    return "".join(f"{c.get('name', '')}{c.get('joinphrase', '')}" for c in credits).strip()


def format_duration(ms: int | None) -> str | None:
    """Format milliseconds as m:ss (or h:mm:ss)."""
    if ms is None:
        return None
    total = round(ms / 1000)
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


# --- Artists -------------------------------------------------------------------------


class ArtistMatch(BaseModel):
    id: str = Field(description="MusicBrainz artist ID (MBID). Pass this to get_artist_releases.")
    name: str
    sort_name: str | None = None
    type: str | None = Field(None, description="Person, Group, Orchestra, Choir, Character…")
    country: str | None = None
    area: str | None = None
    disambiguation: str | None = Field(
        None, description="Short note that tells same-named artists apart."
    )
    begin: str | None = Field(None, description="Birth or formation date.")
    end: str | None = Field(None, description="Death or dissolution date.")
    tags: list[str] = Field(default_factory=list)
    score: int | None = Field(None, description="Search relevance, 0-100.")

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> ArtistMatch:
        life = data.get("life-span") or {}
        tags = sorted(data.get("tags") or [], key=lambda t: -t.get("count", 0))
        return cls(
            id=data["id"],
            name=data["name"],
            sort_name=data.get("sort-name"),
            type=data.get("type"),
            country=data.get("country"),
            area=(data.get("area") or {}).get("name"),
            disambiguation=data.get("disambiguation") or None,
            begin=life.get("begin"),
            end=life.get("end"),
            tags=[t["name"] for t in tags[:5]],
            score=data.get("score"),
        )


class ArtistSearchResult(BaseModel):
    query: str
    total: int = Field(description="Total matches in MusicBrainz (may exceed the number returned).")
    artists: list[ArtistMatch]


# --- Labels --------------------------------------------------------------------------


class LabelMatch(BaseModel):
    id: str = Field(description="MusicBrainz label ID (MBID). Pass this to get_label_releases.")
    name: str
    type: str | None = Field(None, description="Original Production, Imprint, Holding…")
    country: str | None = None
    area: str | None = None
    label_code: int | None = Field(None, description="LC code printed on releases.")
    disambiguation: str | None = None
    founded: str | None = None
    dissolved: str | None = None
    score: int | None = Field(None, description="Search relevance, 0-100.")

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> LabelMatch:
        life = data.get("life-span") or {}
        return cls(
            id=data["id"],
            name=data["name"],
            type=data.get("type"),
            country=data.get("country"),
            area=(data.get("area") or {}).get("name"),
            label_code=data.get("label-code"),
            disambiguation=data.get("disambiguation") or None,
            founded=life.get("begin"),
            dissolved=life.get("end"),
            score=data.get("score"),
        )


class LabelSearchResult(BaseModel):
    query: str
    total: int
    labels: list[LabelMatch]


# --- Releases ------------------------------------------------------------------------


class ReleaseSummary(BaseModel):
    id: str = Field(description="MusicBrainz release ID (MBID). Pass this to get_release.")
    title: str
    artist: str | None = Field(None, description="Credited artist(s).")
    date: str | None = Field(None, description="Release date: YYYY, YYYY-MM or YYYY-MM-DD.")
    country: str | None = None
    status: str | None = Field(None, description="Official, Promotion, Bootleg…")
    primary_type: str | None = Field(None, description="Album, Single, EP, Broadcast, Other.")
    catalog_numbers: list[str] = Field(default_factory=list)
    disambiguation: str | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> ReleaseSummary:
        group = data.get("release-group") or {}
        catnos = [
            li["catalog-number"] for li in data.get("label-info") or [] if li.get("catalog-number")
        ]
        return cls(
            id=data["id"],
            title=data["title"],
            artist=format_artist_credit(data.get("artist-credit")),
            date=data.get("date") or None,
            country=data.get("country"),
            status=data.get("status"),
            primary_type=group.get("primary-type"),
            catalog_numbers=catnos,
            disambiguation=data.get("disambiguation") or None,
        )


class ReleaseList(BaseModel):
    """One page of releases for an artist or label. Sorted by date within the page only."""

    owner_id: str = Field(description="The artist or label MBID these releases belong to.")
    total: int = Field(description="Total releases MusicBrainz has for this artist or label.")
    offset: int
    releases: list[ReleaseSummary]
    next_offset: int | None = Field(
        None, description="Pass as offset to fetch the next page; null if this is the last page."
    )


class Track(BaseModel):
    position: int
    number: str = Field(description="Track number as printed, e.g. '3' or 'A3'.")
    title: str
    artist: str | None = None
    duration: str | None = Field(None, description="m:ss")
    length_ms: int | None = None
    recording_id: str | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Track:
        recording = data.get("recording") or {}
        length = data.get("length") or recording.get("length")
        return cls(
            position=data["position"],
            number=data.get("number") or str(data["position"]),
            title=data.get("title") or recording.get("title", ""),
            artist=format_artist_credit(data.get("artist-credit")),
            duration=format_duration(length),
            length_ms=length,
            recording_id=recording.get("id"),
        )


class Medium(BaseModel):
    position: int
    format: str | None = Field(None, description='CD, 12" Vinyl, Digital Media…')
    title: str | None = None
    tracks: list[Track]

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Medium:
        return cls(
            position=data.get("position", 1),
            format=data.get("format"),
            title=data.get("title") or None,
            tracks=[Track.from_api(t) for t in data.get("tracks") or []],
        )


class LabelCredit(BaseModel):
    label: str | None
    label_id: str | None
    catalog_number: str | None


class ReleaseDetail(BaseModel):
    id: str
    title: str
    artist: str | None
    date: str | None
    country: str | None
    status: str | None
    primary_type: str | None
    barcode: str | None
    release_group_id: str | None
    labels: list[LabelCredit]
    media: list[Medium]
    track_count: int
    total_duration: str | None = Field(None, description="Sum of known track lengths, m:ss.")
    url: str

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> ReleaseDetail:
        group = data.get("release-group") or {}
        media = [Medium.from_api(m) for m in data.get("media") or []]
        tracks = [t for m in media for t in m.tracks]
        lengths = [t.length_ms for t in tracks if t.length_ms is not None]
        labels = [
            LabelCredit(
                label=(li.get("label") or {}).get("name"),
                label_id=(li.get("label") or {}).get("id"),
                catalog_number=li.get("catalog-number"),
            )
            for li in data.get("label-info") or []
        ]
        return cls(
            id=data["id"],
            title=data["title"],
            artist=format_artist_credit(data.get("artist-credit")),
            date=data.get("date") or None,
            country=data.get("country"),
            status=data.get("status"),
            primary_type=group.get("primary-type"),
            barcode=data.get("barcode") or None,
            release_group_id=group.get("id"),
            labels=labels,
            media=media,
            track_count=len(tracks),
            total_duration=format_duration(sum(lengths)) if lengths else None,
            url=f"https://musicbrainz.org/release/{data['id']}",
        )
