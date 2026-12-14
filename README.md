# musicbrainz-mcp

[![CI](https://github.com/byeretzian/musicbrainz-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/byeretzian/musicbrainz-mcp/actions/workflows/ci.yml)

An [MCP](https://modelcontextprotocol.io) server that lets Claude (or any MCP client) look
things up in [MusicBrainz](https://musicbrainz.org), the open music encyclopedia: artists,
labels, discographies, and full tracklists. It is built on the official
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) v2 (`MCPServer`, the
successor to v1's `FastMCP`) and uses the free MusicBrainz web service. No API key needed.

## Tools

| Tool | Use it to | Needs |
|---|---|---|
| `search_artist` | find an artist and their MBID from a name | a name |
| `get_artist_releases` | list an artist's releases, filtered by type and status | artist MBID |
| `search_label` | find a record label and its MBID | a name |
| `get_label_releases` | list a label's releases with catalog numbers | label MBID |
| `get_release` | get one release's tracklist, durations, label, barcode | release MBID |

MusicBrainz identifies everything by MBID, so a typical chain is
`search_* → get_*_releases → get_release`. The tool descriptions spell out that order and
when to choose each tool. All tools return structured output (Pydantic models with an output
schema) and are annotated read-only.

### Behaviour worth knowing

- **Rate limit.** MusicBrainz allows one request per second per client. A shared limiter
  spaces requests out, so parallel tool calls queue instead of getting blocked.
- **Errors the model can act on.** A 404 says the ID may be stale and to search again. A
  503 is retried with backoff (honouring `Retry-After`) before reporting. Timeouts and
  network failures get their own messages. Passing a name where an MBID belongs is caught
  before any request is sent, with a pointer to the right search tool.
- **Paging.** Release lists return `total` and `next_offset`. MusicBrainz returns browse
  results unordered, so each page is sorted by date, and the descriptions tell the model to
  page through when it needs the earliest releases.

## Setup

Requires [uv](https://docs.astral.sh/uv/).

MusicBrainz asks every client to identify itself with a User-Agent of the form
`AppName/version ( contact )`. Set yours in `MUSICBRAINZ_USER_AGENT`. If it is unset, the
server falls back to one that points at this repository and logs a warning.

### Claude Code

```bash
claude mcp add musicbrainz \
  --env MUSICBRAINZ_USER_AGENT="my-music-assistant/1.0 ( you@example.com )" \
  -- uvx --from git+https://github.com/byeretzian/musicbrainz-mcp musicbrainz-mcp
```

Then run `/mcp` inside Claude Code to check it's connected.

### Claude Desktop

Add this to `claude_desktop_config.json` (Settings → Developer → Edit Config) and restart
Claude Desktop:

```json
{
  "mcpServers": {
    "musicbrainz": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/byeretzian/musicbrainz-mcp", "musicbrainz-mcp"],
      "env": {
        "MUSICBRAINZ_USER_AGENT": "my-music-assistant/1.0 ( you@example.com )"
      }
    }
  }
}
```

If Claude Desktop can't find `uvx`, use its full path (`which uvx`).

### From a local checkout

```bash
git clone https://github.com/byeretzian/musicbrainz-mcp && cd musicbrainz-mcp
uv sync
uv run musicbrainz-mcp                       # serve over stdio
uv run mcp dev src/musicbrainz_mcp/server.py # or explore it in the MCP Inspector
```

## Example conversation

The tool results below are what the server returned on 2026-12-13.

> **You:** What were the first albums Warp Records put out, and what's on *Artificial
> Intelligence*?
>
> *Claude calls* `search_label("Warp")`: the top match is **Warp** (GB, founded 1989-07,
> LC 2070, "UK independent label"), ahead of *Disko Warp* (US) and a separate "Warp
> Records" company entry.
>
> *Claude calls* `get_label_releases(label_id="46f0f4cd-…", release_type="album", limit=100)`:
> 1,339 releases in total, with more pages available.
>
> *Claude calls* `get_release(release_id="383b2665-…")`
>
> **Claude:** Warp's first six CD albums, by catalog number:
>
> | Date | Album | Artist | Cat. no. |
> |---|---|---|---|
> | 1991-01-14 | C.C.C.D | Sweet Exorcist | WARPCD1 |
> | 1991-05-21 | Pioneers of the Hypnotic Groove | Various Artists | WARPCD2 |
> | 1991-07-22 | Frequencies | LFO | WARPCD3 |
> | 1991-09-16 | A Word of Science: The 1st & Final Chapter | Nightmares on Wax | WARPCD4 |
> | 1992-06-08 | The Evolution of the Groove | Various Artists | WARPCD5 |
> | 1992-07-06 | Artificial Intelligence | Various Artists | WARPCD6 |
>
> *Artificial Intelligence* (UK CD, 1992-07-06, barcode 5021603060029) runs 52:24 over 10
> tracks:
>
> 1. Polygon Window – The Dice Man (5:12)
> 2. Telefone 529 – Musicology (4:11)
> 3. Crystel – Autechre (4:37)
> 4. The Clan – I.A.O (5:08)
> 5. De-Orbit – Speedy J (6:13)
> 6. Preminition – Musicology (4:04)
> 7. Spiritual High – UP! (7:42)
> 8. The Egg – Autechre (7:34)
> 9. Fill 3 – Speedy J (3:43)
> 10. Loving You Live – Dr Alex Paterson (4:00)
>
> Warp has 1,339 releases listed, so I've only looked at the first page of albums. I can
> page through the rest if you want the full catalogue.

## Development

```bash
uv sync
uv run pytest            # unit + in-memory MCP tests, HTTP mocked with respx
uv run pytest -m live    # smoke tests against the real API (slow, opt-in)
uv run ruff check . && uv run ruff format --check .
```

```
src/musicbrainz_mcp/
  client.py   async httpx client: rate limiter, retries, error mapping
  models.py   Pydantic models that flatten MusicBrainz JSON for the LLM
  server.py   MCPServer, lifespan-managed client, the five tools
tests/        client, models, and end-to-end tool tests over an in-memory MCP client
```

CI (GitHub Actions) runs ruff and the mocked test suite on every push and pull request.
The live tests never run in CI.

## Data and licensing

Code: MIT. MusicBrainz core data is CC0. Some supplementary data is CC BY-NC-SA 3.0; see
the [MusicBrainz data license](https://musicbrainz.org/doc/About/Data_License).
Non-commercial use of the API is free. Commercial users should
[contact MetaBrainz](https://metabrainz.org/supporters).
