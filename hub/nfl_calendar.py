"""The live NFL week comes from ESPN's regular-season calendar.

Week 10 of 2026 opens Tuesday 2026-11-11 at 08:00 UTC, which is 2:00 AM CT.
That is the Tuesday-after-Monday-night boundary. The scoreboard's week number
is the fallback when the calendar block is missing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from hub.http_client import SourceBlocked, SourceFetchError, fetch
from hub.sources.espn import ESPN_SOURCE

SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
_CACHE: dict[int, int] = {}


def week_from_calendar(payload: dict, now: datetime) -> tuple[int, int] | None:
    """Return (season, week) for the regular-season entry that contains `now`."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    leagues = payload.get("leagues") or []
    if not leagues:
        return None
    season = payload.get("season") or {}
    league_season = leagues[0].get("season") or {}
    year = season.get("year") or league_season.get("year")
    if not year:
        return None
    for block in leagues[0].get("calendar") or []:
        if str(block.get("value")) != "2":
            continue
        for entry in block.get("entries") or []:
            start = _parse(entry.get("startDate"))
            end = _parse(entry.get("endDate"))
            if start is None or end is None:
                continue
            if start <= now < end:
                return int(year), int(entry["value"])
    return None


def week_from_scoreboard(payload: dict) -> tuple[int, int] | None:
    season = payload.get("season") or {}
    week = payload.get("week") or {}
    if season.get("type") not in (2, "2"):
        return None
    year = season.get("year")
    number = week.get("number")
    if year is None or number is None:
        return None
    return int(year), int(number)


def espn_week(season: int, *, now: datetime | None = None, data_dir: Path | None = None) -> int | None:
    """The ESPN regular-season week for `season`, or None when the feed is down."""
    if season in _CACHE:
        return _CACHE[season]
    payload = _load(data_dir)
    if payload is None:
        return None
    moment = now or datetime.now(timezone.utc)
    found = week_from_calendar(payload, moment) or week_from_scoreboard(payload)
    if found is None or found[0] != season:
        return None
    _CACHE[season] = found[1]
    return found[1]


def _load(data_dir: Path | None) -> dict | None:
    import json
    folder = data_dir or Path(__file__).resolve().parents[1] / "data"
    try:
        result = fetch(SCOREBOARD_URL, data_dir=folder, source=ESPN_SOURCE, timeout=30, ttl_seconds=3600)
    except (SourceBlocked, SourceFetchError, OSError, ValueError):
        return None
    try:
        return json.loads(result.body)
    except json.JSONDecodeError:
        return None


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def espn_week_scoreboard(season: int, week: int, *, data_dir: Path | None = None) -> dict | None:
    """One week's ESPN scoreboard, or None when the feed is down."""
    import json
    from hub.sources.espn import week_scoreboard_url
    folder = data_dir or Path(__file__).resolve().parents[1] / "data"
    try:
        result = fetch(
            week_scoreboard_url(week, season),
            data_dir=folder,
            source=ESPN_SOURCE,
            timeout=30,
            ttl_seconds=600,
        )
        return json.loads(result.body)
    except (SourceBlocked, SourceFetchError, OSError, ValueError, json.JSONDecodeError):
        return None


def events_are_final(events: list) -> bool:
    if not events:
        return False
    return all(_event_is_final(event) for event in events)


def _event_is_final(event: dict) -> bool:
    comp = (event.get("competitions") or [{}])[0] or {}
    typ = ((comp.get("status") or event.get("status") or {}).get("type")) or {}
    if typ.get("completed") is True:
        return True
    state = str(typ.get("state") or "").lower()
    name = str(typ.get("name") or typ.get("description") or "").lower()
    return state == "post" or "final" in name
