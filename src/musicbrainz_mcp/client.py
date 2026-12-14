"""Async MusicBrainz web-service client.

Handles the parts of the API contract that every caller would otherwise get wrong:

* **Rate limit** - MusicBrainz allows one request per second per client and answers
  503 to anything faster. A lock plus a monotonic timestamp spaces requests out, so
  concurrent tool calls queue instead of tripping the limit.
* **User-Agent** - anonymous clients are throttled harder; the API asks for
  ``AppName/version ( contact )``.
* **Errors** - 404, 400 (bad MBID), 503 and timeouts become typed exceptions with
  messages written for the LLM reading them.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import httpx

from musicbrainz_mcp import __version__

BASE_URL = "https://musicbrainz.org/ws/2"
DEFAULT_USER_AGENT = (
    f"musicbrainz-mcp/{__version__} ( https://github.com/byeretzian/musicbrainz-mcp )"
)


class MusicBrainzError(Exception):
    """Base class. ``str(err)`` is safe to show to the model."""


class NotFoundError(MusicBrainzError):
    pass


class InvalidRequestError(MusicBrainzError):
    pass


class ServiceUnavailableError(MusicBrainzError):
    pass


class RequestTimeoutError(MusicBrainzError):
    pass


def validate_mbid(mbid: str, kind: str) -> str:
    """Return a normalised MBID or raise InvalidRequestError explaining what to do instead."""
    try:
        return str(uuid.UUID(mbid.strip()))
    except (ValueError, AttributeError):
        raise InvalidRequestError(
            f"{mbid!r} is not a MusicBrainz {kind} ID. MBIDs are UUIDs like "
            f"'b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d'. Use the search tool to find one by name."
        ) from None


class RateLimiter:
    """Ensure at least ``interval`` seconds between the start of consecutive requests."""

    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._lock = asyncio.Lock()
        self._last = float("-inf")

    async def wait(self) -> None:
        async with self._lock:
            delay = self._last + self.interval - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._last = time.monotonic()


class MusicBrainzClient:
    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        *,
        base_url: str = BASE_URL,
        min_interval: float = 1.0,
        timeout: float = 15.0,
        max_retries: int = 2,
        retry_backoff: float = 2.0,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            headers={"User-Agent": user_agent, "Accept": "application/json"},
        )
        self._limiter = RateLimiter(min_interval)
        self._max_retries = max_retries
        self._retry_backoff = retry_backoff

    async def __aenter__(self) -> MusicBrainzClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    # -- low level ----------------------------------------------------------------------

    async def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = {**(params or {}), "fmt": "json"}
        for attempt in range(self._max_retries + 1):
            await self._limiter.wait()
            try:
                response = await self._http.get(path, params=params)
            except httpx.TimeoutException:
                raise RequestTimeoutError(
                    "MusicBrainz did not respond in time. The service may be under load; "
                    "try again in a few seconds."
                ) from None
            except httpx.TransportError as exc:
                raise ServiceUnavailableError(f"Could not reach MusicBrainz: {exc}") from None

            if response.status_code == 503 and attempt < self._max_retries:
                await asyncio.sleep(self._retry_delay(response, attempt))
                continue
            return self._handle(response, path)
        raise AssertionError("unreachable")  # pragma: no cover

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After", "")
        if retry_after.isdigit():
            return min(float(retry_after), 10.0)
        return self._retry_backoff * (attempt + 1)

    @staticmethod
    def _handle(response: httpx.Response, path: str) -> dict[str, Any]:
        status = response.status_code
        if status == 200:
            return response.json()
        detail = _error_detail(response)
        if status == 404:
            raise NotFoundError(
                f"Nothing found at {path}. The ID may be wrong or the entity was merged; "
                "search again by name to get a current ID."
            )
        if status == 400:
            raise InvalidRequestError(f"MusicBrainz rejected the request: {detail}")
        if status == 503:
            raise ServiceUnavailableError(
                "MusicBrainz is rate limiting or temporarily unavailable (HTTP 503), "
                "even after retrying. Wait a few seconds and try again."
            )
        raise MusicBrainzError(f"MusicBrainz returned HTTP {status}: {detail}")

    # -- endpoints ----------------------------------------------------------------------

    async def search(self, entity: str, query: str, limit: int, offset: int = 0) -> dict:
        if not query.strip():
            raise InvalidRequestError("The search query is empty.")
        return await self.get(f"/{entity}", {"query": query, "limit": limit, "offset": offset})

    async def browse_releases(
        self,
        *,
        artist: str | None = None,
        label: str | None = None,
        release_type: str | None = None,
        status: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict:
        params: dict[str, Any] = {
            "limit": limit,
            "offset": offset,
            "inc": "release-groups+artist-credits+labels",
        }
        if artist:
            params["artist"] = validate_mbid(artist, "artist")
        if label:
            params["label"] = validate_mbid(label, "label")
        if release_type:
            params["type"] = release_type
        if status:
            params["status"] = status
        return await self.get("/release", params)

    async def lookup_release(self, release_id: str) -> dict:
        mbid = validate_mbid(release_id, "release")
        return await self.get(
            f"/release/{mbid}", {"inc": "recordings+artist-credits+labels+release-groups"}
        )


def _error_detail(response: httpx.Response) -> str:
    try:
        return str(response.json().get("error", response.text))
    except ValueError:
        return response.text[:200] or response.reason_phrase
