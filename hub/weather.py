"""Pre-tip NFL forecasts from free, no-key sources.

Stadium coordinates are the geocoder's stadium hit for the nflverse stadium name.
Open-air games store the kickoff-hour forecast. Dome roofs store a dome flag and
no outdoor numbers. kind='forecast' is never attached to a historical log.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

from hub.current_coverage import SLATE_END, SLATE_START, slate_games
from hub.db import insert_weather
from hub.history import NFL_SOURCE, SCHEDULE_URL, _parquet, _text
from hub.http_client import MIN_DELAY_SECONDS, SourceBlocked, SourceFetchError, fetch
from hub.util import parse_time

CHICAGO = ZoneInfo("America/Chicago")
GEO_SOURCE = "nominatim"
NWS_SOURCE = "nws"
OPEN_METEO_SOURCE = "open-meteo"
MIXED_SOURCE = "nws+open-meteo"
KIND_FORECAST = "forecast"
KIND_ACTUAL = "actual"
NWS_HEADERS = {"Accept": "application/geo+json,application/json;q=0.9"}
DOME_ROOFS = {"dome", "closed"}
OPEN_ROOFS = {"outdoors", "outdoor", "open"}
KM_TO_MPH = 0.621371
MS_TO_MPH = 2.23694
MM_TO_IN = 1 / 25.4
HOUR = timedelta(hours=1, minutes=5)
_WIND_NUMBERS = re.compile(r"\d+(?:\.\d+)?")
_ISO_DURATION = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")

WEATHER_NUMBER_FIELDS = (
    "temp_f",
    "wind_gust_mph",
    "precip_probability",
    "precip_amount_in",
)
WEATHER_TEXT_FIELDS = (
    "weather_kind",
    "weather_valid_time",
    "weather_fetched_at",
    "weather_source",
)


def refresh_weather(
    conn: sqlite3.Connection,
    data_dir,
    *,
    now: datetime | None = None,
    ttl_seconds: float = 0,
    fetcher=None,
    roofs: dict | None = None,
    min_delay: float = MIN_DELAY_SECONDS,
) -> dict:
    """Store a new pre-tip forecast for each remaining open-air NFL game in the window."""
    clock = now or datetime.now(timezone.utc)
    fetched_at = clock.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _label_observed_rows(conn)
    slate = slate_games(conn, clock)
    roof_map = schedule_roofs(data_dir) if roofs is None else roofs
    pull = fetcher or _pull
    games = []
    for game in slate["nfl"]:
        games.append(_one_game(
            conn, data_dir, game, roof_map, fetched_at, pull, ttl_seconds, min_delay,
        ))
    conn.commit()
    forecasts = sum(1 for game in games if game.get("kind") == KIND_FORECAST)
    domes = sum(1 for game in games if game.get("dome") is True)
    misses = sum(1 for game in games if game.get("miss"))
    return {
        "fetched_at": fetched_at,
        "forecasts": forecasts,
        "domes": domes,
        "misses": misses,
        "games": games,
    }


def schedule_roofs(data_dir) -> dict[tuple[str, str], dict]:
    """nflverse roof and stadium name, keyed by gameday and home team. Blank roof stays blank."""
    frame = _parquet(data_dir, SCHEDULE_URL, NFL_SOURCE)
    found = {}
    for record in frame.to_dict(orient="records"):
        day = str(record.get("gameday") or "")[:10]
        home = _text(record.get("home_team"))
        if not day or not home or day < SLATE_START or day > SLATE_END:
            continue
        found[(day, home)] = {
            "roof": _text(record.get("roof")),
            "stadium": _text(record.get("stadium")),
        }
    return found


def select_weather(conn: sqlite3.Connection, game_id: int, cutoff: str) -> dict | None:
    """Latest pre-tip row. A forecast fetched at or after kickoff is left out."""
    rows = [
        dict(row)
        for row in conn.execute(
            """
            SELECT temp_f, wind_mph, wind_gust_mph, precip, precip_probability,
                   precip_amount_in, dome, source, fetched_at, valid_time, kind
              FROM weather
             WHERE game_id=? AND fetched_at < ?
             ORDER BY fetched_at DESC
            """,
            (game_id, cutoff),
        )
    ]
    for row in rows:
        if row.get("kind") == KIND_FORECAST and not (row.get("fetched_at") or "") < cutoff:
            continue
        if weather_known(row):
            return row
    for row in rows:
        if row.get("kind") != KIND_FORECAST:
            return row
    return None


def weather_known(row: dict | None) -> bool:
    """A dome flag, or any kickoff-hour value. A forecast at or after tip does not count."""
    if not row:
        return False
    if row.get("kind") == KIND_FORECAST:
        start = row.get("start_time")
        fetched = row.get("fetched_at")
        if not fetched or (start and not fetched < start):
            return False
    if row.get("dome") == 1:
        return True
    return any(row.get(name) is not None for name in (
        "temp_f", "wind_mph", "wind_gust_mph", "precip_probability", "precip_amount_in",
    ))


def stamp_feature(raw: dict, weather: dict | None) -> None:
    """Copy one pre-tip weather row onto a feature dict. Missing fields stay missing."""
    if not weather:
        return
    dome = weather.get("dome")
    raw["dome"] = None if dome is None else bool(dome)
    raw["wind_mph"] = weather.get("wind_mph")
    raw["rain"] = rain_flag(weather)
    raw["temp_f"] = weather.get("temp_f")
    raw["wind_gust_mph"] = weather.get("wind_gust_mph")
    raw["precip_probability"] = weather.get("precip_probability")
    raw["precip_amount_in"] = weather.get("precip_amount_in")
    raw["weather_kind"] = weather.get("kind")
    raw["weather_valid_time"] = weather.get("valid_time")
    raw["weather_fetched_at"] = weather.get("fetched_at")
    raw["weather_source"] = weather.get("source")


def attach_pre_tip_weather(conn: sqlite3.Connection, record: dict, game: dict) -> None:
    start = game.get("start_time")
    cutoff = start or f"{str(game.get('game_date') or '')[:10]}T23:59:59Z"
    stamp_feature(record, select_weather(conn, int(game["id"]), cutoff))


def feature_extras(record: dict, num) -> dict:
    extras = {}
    for name in WEATHER_NUMBER_FIELDS:
        value = num(name)
        if value is not None:
            extras[name] = value
    for name in WEATHER_TEXT_FIELDS:
        value = record.get(name)
        if value is None:
            continue
        if isinstance(value, float) and math.isnan(value):
            continue
        extras[name] = str(value)
    return extras


def rain_flag(weather: dict) -> bool | None:
    if weather.get("dome") == 1:
        return None
    precip = str(weather.get("precip") or "").lower()
    if precip in {"rain", "snow"}:
        return True
    probability = weather.get("precip_probability")
    amount = weather.get("precip_amount_in")
    if probability is None and amount is None:
        return None
    if (probability is not None and float(probability) >= 50) or (amount is not None and float(amount) > 0):
        return True
    return False


def dome_value(roof: str | None, stored_dome) -> int | None:
    """1 for a closed roof, 0 for outdoors, and None when the schedule roof is blank."""
    text = (roof or "").strip().lower()
    if text in DOME_ROOFS:
        return 1
    if text in OPEN_ROOFS:
        return 0
    if stored_dome == 1:
        return 1
    return None


def parse_wind_mph(text: str | None) -> float | None:
    """NWS writes '2 mph' or '5 to 10 mph'. The high end of that sustained band is the speed."""
    numbers = [float(item) for item in _WIND_NUMBERS.findall(str(text or ""))]
    if not numbers:
        return None
    return max(numbers)


def period_covering(periods: list, kickoff: datetime) -> dict | None:
    for period in periods:
        try:
            start = parse_time(str(period["startTime"]))
            end = parse_time(str(period["endTime"]))
        except (KeyError, ValueError):
            continue
        if start <= kickoff < end:
            return period
    return None


def grid_at(values: list, kickoff: datetime, *, amount: bool) -> float | None:
    """Shortest grid interval that contains kickoff. An amount longer than an hour is not stored."""
    best: tuple[timedelta, float] | None = None
    for item in values or []:
        parsed = _valid_interval(str(item.get("validTime") or ""))
        if parsed is None or item.get("value") is None:
            continue
        start, duration = parsed
        if start <= kickoff < start + duration and (best is None or duration < best[0]):
            best = (duration, float(item["value"]))
    if best is None:
        return None
    if amount and best[0] > HOUR:
        return None
    return best[1]


def forecast_from_nws(hourly: dict, grid: dict, kickoff: datetime) -> dict | None:
    periods = ((hourly or {}).get("properties") or {}).get("periods") or []
    period = period_covering(periods, kickoff)
    if period is None:
        return None
    temp = _fahrenheit(period.get("temperature"), period.get("temperatureUnit"))
    wind = parse_wind_mph(period.get("windSpeed"))
    probability = _percent((period.get("probabilityOfPrecipitation") or {}).get("value"))
    props = (grid or {}).get("properties") or {}
    gust = _speed(
        grid_at((props.get("windGust") or {}).get("values") or [], kickoff, amount=False),
        (props.get("windGust") or {}).get("uom"),
    )
    amount = _inches(
        grid_at((props.get("quantitativePrecipitation") or {}).get("values") or [], kickoff, amount=True),
        (props.get("quantitativePrecipitation") or {}).get("uom"),
    )
    return _forecast_row(
        temp_f=temp,
        wind_mph=wind,
        wind_gust_mph=gust,
        precip_probability=probability,
        precip_amount_in=amount,
        valid_time=_utc_stamp(parse_time(str(period["startTime"]))),
        source=NWS_SOURCE,
        summary=str(period.get("shortForecast") or ""),
    )


def forecast_from_open_meteo(payload: dict, kickoff: datetime) -> dict | None:
    hourly = (payload or {}).get("hourly") or {}
    times = hourly.get("time") or []
    target = kickoff.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    index = None
    for position, stamp in enumerate(times):
        try:
            moment = parse_time(str(stamp))
        except ValueError:
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        moment = moment.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
        if moment == target:
            index = position
            break
    if index is None:
        return None

    def at(name: str) -> float | None:
        values = hourly.get(name) or []
        if index >= len(values) or values[index] is None:
            return None
        return float(values[index])

    return _forecast_row(
        temp_f=at("temperature_2m"),
        wind_mph=at("wind_speed_10m"),
        wind_gust_mph=None if at("wind_gusts_10m") is None else round(at("wind_gusts_10m"), 1),
        precip_probability=at("precipitation_probability"),
        precip_amount_in=None if at("precipitation") is None else round(at("precipitation"), 3),
        valid_time=_utc_stamp(target),
        source=OPEN_METEO_SOURCE,
        summary="",
    )


def choose_stadium(results: list) -> dict | None:
    """First result whose type is stadium. A city or a street is not a coordinate."""
    for item in results or []:
        if item.get("type") != "stadium":
            continue
        try:
            latitude = float(item["lat"])
            longitude = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        return {"latitude": latitude, "longitude": longitude}
    return None


def format_weather_report(payload: dict) -> str:
    lines = [
        f"NFL weather refresh at {payload['fetched_at']}.",
        "Open-air rows are kind=forecast, fetched before kickoff. Dome rows are a roof flag with no outdoor numbers.",
        f"Forecasts stored: {payload['forecasts']}. Domes: {payload['domes']}. Misses: {payload['misses']}.",
    ]
    for game in payload["games"]:
        lines.append(_report_line(game))
    return "\n".join(lines)


def _one_game(conn, data_dir, game, roof_map, fetched_at, pull, ttl_seconds, min_delay) -> dict:
    stored = conn.execute(
        "SELECT venue, home_team, away_team, game_date, start_time FROM games WHERE id=?",
        (game["id"],),
    ).fetchone()
    home = stored["home_team"] if stored is not None else game["home"]
    away = stored["away_team"] if stored is not None else game["away"]
    game_date = stored["game_date"] if stored is not None else game["game_date"]
    start = stored["start_time"] if stored is not None else game.get("start_time")
    meta = roof_map.get((str(game_date)[:10], home), {})
    stadium = (stored["venue"] if stored is not None and stored["venue"] else None) or meta.get("stadium")
    roof = meta.get("roof")
    previous = conn.execute(
        "SELECT dome FROM weather WHERE game_id=? ORDER BY fetched_at DESC LIMIT 1",
        (game["id"],),
    ).fetchone()
    stored_dome = None if previous is None else previous["dome"]
    dome = dome_value(roof, stored_dome)
    row = {
        "game_id": game["id"],
        "away": away,
        "home": home,
        "game_date": game_date,
        "start_time": start,
        "kickoff_ct": _kickoff_ct(start),
        "stadium": stadium,
        "roof": roof,
        "latitude": None,
        "longitude": None,
        "dome": True if dome == 1 else False if dome == 0 else None,
        "kind": None,
        "source": None,
        "fetched_at": fetched_at,
        "valid_time": None,
        "temp_f": None,
        "wind_mph": None,
        "wind_gust_mph": None,
        "precip_probability": None,
        "precip_amount_in": None,
        "miss": None,
    }
    if dome == 1:
        _store_dome(conn, game["id"], fetched_at)
        row["kind"] = KIND_ACTUAL
        row["source"] = NFL_SOURCE
    if not stadium:
        row["miss"] = "games.venue is empty and the schedule has no stadium name"
        return row
    coordinate = _coordinate(conn, data_dir, home, stadium, roof, fetched_at, pull, ttl_seconds, min_delay)
    if coordinate is None:
        row["miss"] = f"no stadium geocode for {stadium}"
        return row
    row["latitude"] = coordinate["latitude"]
    row["longitude"] = coordinate["longitude"]
    if dome == 1:
        return row
    if start and fetched_at >= start:
        row["miss"] = "fetched_at is not before kickoff"
        return row
    if not start:
        row["miss"] = "kickoff time is missing, so a forecast hour cannot be chosen"
        return row
    forecast, error = _forecast_for(
        coordinate["latitude"], coordinate["longitude"], parse_time(start),
        data_dir, pull, ttl_seconds, min_delay,
    )
    if forecast is None:
        row["miss"] = error or "no kickoff-hour forecast"
        return row
    forecast["dome"] = dome
    forecast["fetched_at"] = fetched_at
    insert_weather(conn, game_id=game["id"], **forecast)
    row.update({
        "kind": KIND_FORECAST,
        "source": forecast["source"],
        "valid_time": forecast["valid_time"],
        "temp_f": forecast["temp_f"],
        "wind_mph": forecast["wind_mph"],
        "wind_gust_mph": forecast["wind_gust_mph"],
        "precip_probability": forecast["precip_probability"],
        "precip_amount_in": forecast["precip_amount_in"],
        "dome": False if dome == 0 else None,
        "miss": error,
    })
    return row


def _coordinate(conn, data_dir, team, name, roof, fetched_at, pull, ttl_seconds, min_delay) -> dict | None:
    existing = conn.execute(
        """
        SELECT latitude, longitude FROM stadiums
         WHERE sport='nfl' AND team=? AND name=? AND source=?
        """,
        (team, name, GEO_SOURCE),
    ).fetchone()
    if existing is not None:
        conn.execute(
            """
            UPDATE stadiums SET roof=?, fetched_at=?
             WHERE sport='nfl' AND team=? AND name=? AND source=?
            """,
            (roof, fetched_at, team, name, GEO_SOURCE),
        )
        return {"latitude": existing["latitude"], "longitude": existing["longitude"]}
    try:
        result = pull(
            nominatim_url(name), data_dir=data_dir, source=GEO_SOURCE,
            ttl_seconds=ttl_seconds, min_delay=min_delay, timeout=30,
        )
        payload = json.loads(result.body.decode("utf-8"))
    except (SourceBlocked, SourceFetchError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    chosen = choose_stadium(payload if isinstance(payload, list) else [])
    if chosen is None:
        return None
    conn.execute(
        """
        INSERT INTO stadiums (sport, team, name, latitude, longitude, roof, source, fetched_at)
        VALUES ('nfl', ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (sport, team, name, source) DO UPDATE SET
          latitude=excluded.latitude,
          longitude=excluded.longitude,
          roof=excluded.roof,
          fetched_at=excluded.fetched_at
        """,
        (team, name, chosen["latitude"], chosen["longitude"], roof, GEO_SOURCE, fetched_at),
    )
    return chosen


def _store_dome(conn, game_id: int, fetched_at: str) -> None:
    already = conn.execute(
        "SELECT 1 FROM weather WHERE game_id=? AND dome=1 LIMIT 1",
        (game_id,),
    ).fetchone()
    if already is not None:
        return
    insert_weather(
        conn, game_id=game_id, dome=1, source=NFL_SOURCE, fetched_at=fetched_at, kind=KIND_ACTUAL,
    )


def _forecast_for(lat, lon, kickoff, data_dir, pull, ttl_seconds, min_delay) -> tuple[dict | None, str | None]:
    nws, nws_error = _nws(lat, lon, kickoff, data_dir, pull, ttl_seconds, min_delay)
    if nws is not None and _complete(nws):
        return nws, None
    other, other_error = _open_meteo(lat, lon, kickoff, data_dir, pull, ttl_seconds, min_delay)
    if nws is not None and other is not None:
        merged = dict(nws)
        mixed = False
        for field in ("wind_gust_mph", "precip_amount_in", "precip_probability", "temp_f", "wind_mph"):
            if merged.get(field) is None and other.get(field) is not None:
                merged[field] = other[field]
                mixed = True
        if mixed:
            merged["source"] = MIXED_SOURCE
            merged["precip"] = merged.get("precip") or other.get("precip")
        return merged, None
    if nws is not None:
        return nws, nws_error
    if other is not None:
        return other, None
    return None, "; ".join(item for item in (nws_error, other_error) if item) or "no kickoff-hour forecast"


def _nws(lat, lon, kickoff, data_dir, pull, ttl_seconds, min_delay) -> tuple[dict | None, str | None]:
    try:
        points = json.loads(pull(
            nws_points_url(lat, lon), data_dir=data_dir, source=NWS_SOURCE,
            ttl_seconds=ttl_seconds, min_delay=min_delay, timeout=40, headers=NWS_HEADERS,
        ).body.decode("utf-8"))
        hourly_url = (points.get("properties") or {}).get("forecastHourly")
        grid_url = (points.get("properties") or {}).get("forecastGridData")
        if not hourly_url or not grid_url:
            return None, "NWS points payload has no hourly forecast"
        hourly = json.loads(pull(
            hourly_url, data_dir=data_dir, source=NWS_SOURCE,
            ttl_seconds=ttl_seconds, min_delay=min_delay, timeout=40, headers=NWS_HEADERS,
        ).body.decode("utf-8"))
        grid = json.loads(pull(
            grid_url, data_dir=data_dir, source=NWS_SOURCE,
            ttl_seconds=ttl_seconds, min_delay=min_delay, timeout=60, headers=NWS_HEADERS,
        ).body.decode("utf-8"))
    except (SourceBlocked, SourceFetchError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        return None, str(exc)
    forecast = forecast_from_nws(hourly, grid, kickoff)
    if forecast is None:
        return None, "NWS hourly forecast does not cover kickoff"
    missing = _missing(forecast)
    return forecast, (f"NWS kickoff hour is missing {', '.join(missing)}" if missing else None)


def _open_meteo(lat, lon, kickoff, data_dir, pull, ttl_seconds, min_delay) -> tuple[dict | None, str | None]:
    try:
        payload = json.loads(pull(
            open_meteo_url(lat, lon, kickoff), data_dir=data_dir, source=OPEN_METEO_SOURCE,
            ttl_seconds=ttl_seconds, min_delay=min_delay, timeout=40,
        ).body.decode("utf-8"))
    except (SourceBlocked, SourceFetchError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        return None, str(exc)
    forecast = forecast_from_open_meteo(payload, kickoff)
    if forecast is None:
        return None, "Open-Meteo hourly forecast does not cover kickoff"
    return forecast, None


def _complete(forecast: dict) -> bool:
    return not _missing(forecast)


def _missing(forecast: dict) -> list[str]:
    return [
        name for name in ("temp_f", "wind_mph", "wind_gust_mph", "precip_probability", "precip_amount_in")
        if forecast.get(name) is None
    ]


def _forecast_row(*, temp_f, wind_mph, wind_gust_mph, precip_probability, precip_amount_in, valid_time, source, summary) -> dict:
    return {
        "temp_f": temp_f,
        "wind_mph": wind_mph,
        "wind_gust_mph": wind_gust_mph,
        "precip_probability": precip_probability,
        "precip_amount_in": precip_amount_in,
        "precip": _precip_word(summary, precip_probability, precip_amount_in),
        "valid_time": valid_time,
        "kind": KIND_FORECAST,
        "source": source,
        "dome": None,
    }


def _precip_word(summary: str, probability, amount) -> str | None:
    text = summary.lower()
    if "snow" in text:
        return "snow"
    if "rain" in text or "drizzle" in text or "shower" in text:
        return "rain"
    if (amount is not None and amount > 0) or (probability is not None and probability >= 50):
        return "rain"
    return None


def _label_observed_rows(conn) -> None:
    """Schedule rows that already have a temperature, a wind, or a dome are observations."""
    conn.execute(
        """
        UPDATE weather
           SET kind='actual'
         WHERE kind IS NULL
           AND source IN ('nflverse', 'espn')
           AND (temp_f IS NOT NULL OR wind_mph IS NOT NULL OR dome = 1)
        """
    )


def _pull(url, **kwargs):
    return fetch(url, **kwargs)


def nominatim_url(name: str) -> str:
    return (
        "https://nominatim.openstreetmap.org/search?q="
        + quote(name)
        + "&format=jsonv2&limit=3"
    )


def nws_points_url(latitude: float, longitude: float) -> str:
    return f"https://api.weather.gov/points/{latitude},{longitude}"


def open_meteo_url(latitude: float, longitude: float, kickoff: datetime) -> str:
    start = kickoff.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    from datetime import timedelta
    end = start + timedelta(hours=4)
    return (
        "https://api.open-meteo.com/v1/forecast?"
        f"latitude={latitude}&longitude={longitude}"
        "&hourly=temperature_2m,wind_speed_10m,wind_gusts_10m,precipitation_probability,precipitation"
        "&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch"
        f"&timezone=UTC&start_date={start.date().isoformat()}&end_date={end.date().isoformat()}"
    )


def _fahrenheit(value, unit) -> float | None:
    if value is None:
        return None
    text = str(unit or "F").upper()
    if text.startswith("F"):
        return float(value)
    if text.startswith("C"):
        return float(value) * 9.0 / 5.0 + 32.0
    return None


def _percent(value) -> float | None:
    if value is None:
        return None
    return float(value)


def _speed(value, uom) -> float | None:
    if value is None:
        return None
    unit = str(uom or "").lower()
    if "km_h" in unit or "km/h" in unit:
        return round(float(value) * KM_TO_MPH, 1)
    if "m_s" in unit or "m/s" in unit:
        return round(float(value) * MS_TO_MPH, 1)
    if "mph" in unit or "mile" in unit:
        return round(float(value), 1)
    return None


def _inches(value, uom) -> float | None:
    if value is None:
        return None
    unit = str(uom or "").lower()
    if unit.endswith("mm") or ":mm" in unit or unit == "mm":
        return round(float(value) / 25.4, 3)
    if "inch" in unit:
        return round(float(value), 3)
    return None


def _valid_interval(text: str) -> tuple[datetime, timedelta] | None:
    if "/" not in text:
        return None
    start_text, duration_text = text.split("/", 1)
    match = _ISO_DURATION.fullmatch(duration_text)
    if match is None or duration_text == "PT":
        return None
    try:
        start = parse_time(start_text)
    except ValueError:
        return None
    duration = timedelta(
        hours=int(match.group(1) or 0),
        minutes=int(match.group(2) or 0),
        seconds=int(match.group(3) or 0),
    )
    if duration.total_seconds() <= 0:
        return None
    return start, duration


def _utc_stamp(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _kickoff_ct(start: str | None) -> str | None:
    if not start:
        return None
    try:
        local = parse_time(start).astimezone(CHICAGO)
    except ValueError:
        return None
    return local.strftime("%a %b %-d %-I:%M %p CT")


def _report_line(game: dict) -> str:
    where = game.get("stadium") or "stadium not named"
    roof = game.get("roof") or "roof blank on the schedule"
    place = f"{game['away']} @ {game['home']} {game.get('kickoff_ct') or game.get('game_date')} {where} ({roof})"
    if game.get("latitude") is not None:
        place += f" {game['latitude']:.4f},{game['longitude']:.4f} nominatim"
    if game.get("dome") is True:
        return f"{place}: dome"
    if game.get("kind") != KIND_FORECAST:
        return f"{place}: {game.get('miss') or 'forecast not stored'}"
    temp = _num(game.get("temp_f"), "°F")
    wind = _num(game.get("wind_mph"), " mph wind")
    gust = _num(game.get("wind_gust_mph"), " mph gust")
    probability = "precip n/a" if game.get("precip_probability") is None else f"precip {game['precip_probability']:g}%"
    amount = "amount n/a" if game.get("precip_amount_in") is None else f"{game['precip_amount_in']:.3f} in"
    line = (
        f"{place}: {temp}, {wind}, {gust}, {probability}, {amount}, "
        f"kickoff hour {game.get('valid_time')}, fetched_at {game.get('fetched_at')}, "
        f"kind {game.get('kind')}, source {game.get('source')}"
    )
    if game.get("miss"):
        line += f" ({game['miss']})"
    if game.get("roof") is None:
        line += "; schedule roof is blank, so this is the outdoor hour and not a dome flag"
    return line


def _num(value, suffix: str) -> str:
    if value is None:
        return "n/a"
    return f"{value:g}{suffix}"
