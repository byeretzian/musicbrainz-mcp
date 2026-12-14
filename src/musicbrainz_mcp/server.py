"""MCP server exposing MusicBrainz search and lookup tools."""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from musicbrainz_mcp import __version__
from musicbrainz_mcp.client import DEFAULT_USER_AGENT, MusicBrainzClient, MusicBrainzError
from musicbrainz_mcp.models import (
    ArtistMatch,
    ArtistSearchResult,
    LabelMatch,
    LabelSearchResult,
    ReleaseDetail,
    ReleaseList,
    ReleaseSummary,
)

logger = logging.getLogger(__name__)

USER_AGENT_ENV = "MUSICBRAINZ_USER_AGENT"

INSTRUCTIONS = """\
Tools for the MusicBrainz open music encyclopedia. Lookups need MusicBrainz IDs (MBIDs),
so start from a name with search_artist or search_label, then pass the returned id to
get_artist_releases / get_label_releases, then pass a release id to get_release for the
tracklist. Requests are limited to one per second, so prefer fewer, targeted calls.
"""

ReleaseType = Literal["album", "single", "ep", "compilation", "live", "soundtrack", "remix"]
ReleaseStatus = Literal["official", "promotion", "bootleg"]
Limit = Annotated[int, Field(ge=1, le=100, description="Maximum results to return (1-100).")]
Offset = Annotated[int, Field(ge=0, description="Skip this many results, for paging.")]

# Every tool only reads from a public external database.
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True, idempotent_hint=True)


@dataclass
class AppContext:
    client: MusicBrainzClient


def default_client_factory() -> MusicBrainzClient:
    user_agent = os.environ.get(USER_AGENT_ENV, "").strip()
    if not user_agent:
        logger.warning(
            "%s is not set; using %r. MusicBrainz asks each app to identify itself, e.g. "
            "'MyApp/1.0 ( you@example.com )'.",
            USER_AGENT_ENV,
            DEFAULT_USER_AGENT,
        )
        user_agent = DEFAULT_USER_AGENT
    return MusicBrainzClient(user_agent)


def _client(ctx: Context) -> MusicBrainzClient:
    return ctx.request_context.lifespan_context.client


def _sort_by_date(releases: list[ReleaseSummary]) -> list[ReleaseSummary]:
    # Undated releases go last; MusicBrainz browse results are not ordered.
    return sorted(releases, key=lambda r: (r.date is None, r.date or ""))


def _release_list(owner_id: str, data: dict, offset: int) -> ReleaseList:
    releases = _sort_by_date([ReleaseSummary.from_api(r) for r in data.get("releases", [])])
    total = data.get("release-count", len(releases))
    next_offset = offset + len(releases)
    return ReleaseList(
        owner_id=owner_id,
        total=total,
        offset=offset,
        releases=releases,
        next_offset=next_offset if next_offset < total and releases else None,
    )


def build_server(
    client_factory: Callable[[], MusicBrainzClient] = default_client_factory,
) -> MCPServer:
    """Create the server. Tests pass a factory for a client with no rate-limit delay."""

    @asynccontextmanager
    async def lifespan(_server: MCPServer) -> AsyncIterator[AppContext]:
        client = client_factory()
        try:
            yield AppContext(client=client)
        finally:
            await client.aclose()

    mcp = MCPServer(
        "musicbrainz", version=__version__, instructions=INSTRUCTIONS, lifespan=lifespan
    )

    @mcp.tool(annotations=READ_ONLY)
    async def search_artist(
        query: Annotated[str, Field(description="Artist name, e.g. 'Radiohead' or 'Björk'.")],
        ctx: Context,
        limit: Limit = 5,
    ) -> ArtistSearchResult:
        """Find musicians, bands or other artists by name and get their MusicBrainz IDs.

        Use this first whenever the user names an artist: every other artist tool needs the
        `id` returned here. Results are ranked by relevance (score 100 = exact match). Check
        `disambiguation`, `country` and `type` to pick the right one when several artists
        share a name. Advanced Lucene syntax works too, e.g. 'artist:"Low" AND country:US'.
        Do not use this for record labels (use search_label) or albums (use
        get_artist_releases on the artist).
        """
        try:
            data = await _client(ctx).search("artist", query, limit)
        except MusicBrainzError as exc:
            raise ToolError(str(exc)) from exc
        return ArtistSearchResult(
            query=query,
            total=data.get("count", 0),
            artists=[ArtistMatch.from_api(a) for a in data.get("artists", [])],
        )

    @mcp.tool(annotations=READ_ONLY)
    async def get_artist_releases(
        artist_id: Annotated[str, Field(description="Artist MBID from search_artist.")],
        ctx: Context,
        release_type: Annotated[
            ReleaseType | None, Field(description="Only this kind of release, e.g. 'album'.")
        ] = None,
        status: Annotated[
            ReleaseStatus | None,
            Field(description="Only this status. Use 'official' to skip bootlegs and promos."),
        ] = None,
        limit: Limit = 25,
        offset: Offset = 0,
    ) -> ReleaseList:
        """List the releases (albums, singles, EPs…) credited to an artist.

        Use this for discographies and questions like "what albums did X put out" or "when
        did X release Y". Needs an artist MBID: call search_artist first if you only have a
        name. MusicBrainz stores every edition separately (each country, format, reissue),
        so the same title can appear several times; filter with release_type='album' and
        status='official' for a cleaner list. Results are paged (up to 100 per call) and
        MusicBrainz does not order them, so each page is sorted by date but a later page can
        hold earlier releases: if `next_offset` is set and you need the full or earliest
        list, call again with that offset. For one release's tracklist, pass its `id` to
        get_release.
        """
        try:
            data = await _client(ctx).browse_releases(
                artist=artist_id,
                release_type=release_type,
                status=status,
                limit=limit,
                offset=offset,
            )
        except MusicBrainzError as exc:
            raise ToolError(str(exc)) from exc
        return _release_list(artist_id, data, offset)

    @mcp.tool(annotations=READ_ONLY)
    async def search_label(
        query: Annotated[str, Field(description="Label name, e.g. 'Warp' or 'Blue Note'.")],
        ctx: Context,
        limit: Limit = 5,
    ) -> LabelSearchResult:
        """Find record labels by name and get their MusicBrainz IDs.

        Use this when the user names a record label, imprint or publisher, before calling
        get_label_releases. Check `country`, `founded` and `disambiguation` to choose between
        labels with the same name. Not for artists (use search_artist).
        """
        try:
            data = await _client(ctx).search("label", query, limit)
        except MusicBrainzError as exc:
            raise ToolError(str(exc)) from exc
        return LabelSearchResult(
            query=query,
            total=data.get("count", 0),
            labels=[LabelMatch.from_api(lbl) for lbl in data.get("labels", [])],
        )

    @mcp.tool(annotations=READ_ONLY)
    async def get_label_releases(
        label_id: Annotated[str, Field(description="Label MBID from search_label.")],
        ctx: Context,
        release_type: Annotated[
            ReleaseType | None, Field(description="Only this kind of release, e.g. 'album'.")
        ] = None,
        limit: Limit = 25,
        offset: Offset = 0,
    ) -> ReleaseList:
        """List releases put out by a record label, with artist, date and catalog number.

        Use this for "what has label X released" or to see a label's roster. Needs a label
        MBID: call search_label first if you only have a name. Large labels have thousands
        of releases, so results are paged (up to 100 per call); follow `next_offset` for more.
        Each page is sorted by date, but pages are not in date order overall. Pass a release
        `id` to get_release for its tracklist.
        """
        try:
            data = await _client(ctx).browse_releases(
                label=label_id, release_type=release_type, limit=limit, offset=offset
            )
        except MusicBrainzError as exc:
            raise ToolError(str(exc)) from exc
        return _release_list(label_id, data, offset)

    @mcp.tool(annotations=READ_ONLY)
    async def get_release(
        release_id: Annotated[
            str,
            Field(description="Release MBID from get_artist_releases or get_label_releases."),
        ],
        ctx: Context,
    ) -> ReleaseDetail:
        """Get one release's full details: tracklist with durations, labels, catalog
        number, barcode, format and date.

        Use this for "what's on album X", track order, song lengths, or which label put a
        record out. Needs a release MBID; get one from get_artist_releases or
        get_label_releases. Multi-disc releases list each disc under `media`.
        """
        try:
            data = await _client(ctx).lookup_release(release_id)
        except MusicBrainzError as exc:
            raise ToolError(str(exc)) from exc
        return ReleaseDetail.from_api(data)

    return mcp


mcp = build_server()


def main() -> None:
    """Console-script entry point: serve over stdio."""
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    mcp.run()


if __name__ == "__main__":
    main()
