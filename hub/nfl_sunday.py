"""Sunday Week 9 locks: injuries, one starting quarterback, roofs, weather, audit."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from hub.http_client import SourceBlocked, SourceFetchError, fetch
from hub.line_grades import _canon
from hub.nfl_markets import board_rows
from hub.nfl_roster import ESPN_TEAMS, normalize_person
from hub.sources.espn import ESPN_SOURCE, week_scoreboard_url
from hub.weather import open_meteo_url

CHICAGO = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")
HARD_OUT = {
    "out", "injured reserve", "ir", "doubtful", "pup", "suspended",
    "nfi", "non-football injury", "practice squad", "practice-squad", "inactive",
}
MUST_BE_GONE = (
    "Garrett Wilson",
    "Bam Knight",
    "Kendrick Bourne",
    "Erick All",
    "Travis Etienne",
    "Tyrone Tracy Jr.",
    "Sam Darnold",
)
ROOF_OVERRIDE = {
    "CIN@ATL": "indoor",
    "DAL@IND": "dome",
    "CLE@NO": "dome",
    "HOU@LAC": "canopy",
}
# Home stadiums that are enclosed. Retractables count as closed (no weather)
# unless the team confirms the roof is open.
HOME_ROOF = {
    "ATL": "retractable",
    "DET": "dome",
    "NO": "dome",
    "MIN": "dome",
    "LV": "dome",
    "LAR": "canopy",
    "LAC": "canopy",
    "ARI": "retractable",
    "DAL": "retractable",
    "HOU": "retractable",
    "IND": "retractable",
}
OPEN_ROOF = {"open", "opened", "roof open", "open-air"}
INDOOR = {"indoor", "dome", "canopy", "closed", "retractable"}

# Confirmed Week 12 2026 starters (injury replacements and recent changes).
# These beat a stale ESPN depth chart. NE / LAC / SF were already locked.
QB1_CONFIRMED = {
    "NE": "Tommy DeVito",
    "LAC": "DJ Uiagalelei",       # Herbert in concussion protocol
    "SF": "Mac Jones",            # Purdy ankle
    "IND": "Anthony Richardson Sr.",  # Jones waived Nov 20
    "NYG": "J.J. McCarthy",       # Winston is the backup
    "ARI": "Josh Johnson",        # Beck out, back spasms
}
# Never allow these names to be published as QB1.
NOT_QB1 = {
    "Daniel Jones",
    "Jameis Winston",
}


def prepare(data_dir, *, season: int = 2026, week: int = 9) -> dict:
    injuries = _injuries(data_dir)
    charts, skill = _depth_charts(data_dir)
    board = _scoreboard(data_dir, season, week)
    return {"injuries": injuries, "depth": charts, "skill": skill, "scoreboard": board, "season": season, "week": week}


def excluded_names(pack: dict) -> set[str]:
    found = set()
    for row in pack.get("injuries") or []:
        if _hard(row.get("status")):
            found.add(normalize_person(row["name"]))
    return found


def questionable_map(pack: dict) -> dict[str, dict]:
    found = {}
    for row in pack.get("injuries") or []:
        if str(row.get("status") or "").lower() != "questionable":
            continue
        found[normalize_person(row["name"])] = {"injury_status": "Q", "injury_note": row.get("note") or "Questionable"}
    return found


def qb1_by_team(pack: dict, priors: dict[str, list[dict]]) -> dict[str, str]:
    """Highest healthy depth-chart quarterback, else the active passer with the most attempts.

    A confirmed starter (beat wire or the ESPN/injury starter feed in QB1_CONFIRMED)
    overrides a stale depth chart. Waived or named non-starters never stick as QB1.
    """
    chosen = {}
    depth = pack.get("depth") or {}
    blocked = excluded_names(pack)
    if int(pack.get("season") or 0) == 2026 and int(pack.get("week") or 0) == 12:
        blocked = blocked | {normalize_person(name) for name in NOT_QB1}
    rostered = {
        team: {normalize_person(player.get("player_name") or player.get("name") or "") for player in players}
        for team, players in (priors or {}).items()
    }
    for team, names in depth.items():
        on_club = rostered.get(team)
        for name in names:
            norm = normalize_person(name)
            if norm in blocked:
                continue
            if on_club is not None and norm not in on_club:
                continue
            chosen[team] = name
            break
    for team, players in (priors or {}).items():
        if team in chosen:
            continue
        qbs = [
            player for player in players
            if player.get("position") == "QB" and normalize_person(player.get("player_name") or "") not in blocked
        ]
        if not qbs:
            continue
        qbs.sort(key=lambda player: player.get("pass_attempts_n") or 0, reverse=True)
        chosen[team] = qbs[0]["player_name"]
    # Confirmed starters and any beat-wire / ESPN starter feed on the pack win last.
    # Hard-coded confirmations are for this week only so a later Sunday refresh cannot freeze them.
    verified = {}
    if int(pack.get("season") or 0) == 2026 and int(pack.get("week") or 0) == 12:
        verified.update(QB1_CONFIRMED)
    verified.update(pack.get("starters") or pack.get("espn_starters") or {})
    for team, name in verified.items():
        club = _canon(team)
        if not name or normalize_person(name) in blocked:
            continue
        on_club = rostered.get(club)
        if on_club is not None and normalize_person(name) not in on_club:
            # Honor a pack- or week-confirmed name even if the prior roster is a step behind.
            feed = pack.get("starters") or pack.get("espn_starters") or {}
            if club not in feed and club not in verified:
                continue
        prev = chosen.get(club)
        chosen[club] = name
        if prev and normalize_person(prev) != normalize_person(name):
            print(f"sunday audit: QB1 override {club}: {prev} -> {name}", flush=True)
    return chosen



def _resolve_roof(game_id: str, home: str | None, live_roof, sched_roof) -> str:
    """Stadium type by home team. Retractables stay closed unless someone confirms open."""
    incoming = (live_roof or sched_roof or "").strip().lower()
    mapped = ROOF_OVERRIDE.get(game_id) or HOME_ROOF.get(_canon(home or ""))
    if mapped:
        if incoming in OPEN_ROOF:
            return "outdoor"
        if mapped in {"dome", "canopy", "indoor"}:
            return mapped
        return "indoor"
    return incoming or "outdoor"


def apply_game_facts(game: dict, pack: dict, coords: dict) -> dict:
    label = game["id"]
    live = (pack.get("scoreboard") or {}).get(label) or {}
    roof = _resolve_roof(label, game.get("home"), live.get("roof"), game.get("roof"))
    kick = live.get("kickoff_ct") or game.get("kickoff_ct")
    iso = live.get("kickoff") or game.get("kickoff")
    day = _day(iso)
    weather = None
    if roof not in INDOOR and coords.get(game["home"]):
        weather = _weather(coords[game["home"]], iso)
        if weather:
            weather["checked_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            try:
                if iso and 0 <= (datetime.fromisoformat(iso.replace("Z", "+00:00")) - datetime.now(UTC)).total_seconds() <= 3.5 * 3600:
                    weather = merge_observed(weather, observed_now(coords[game["home"]]))
            except Exception:
                pass
    return {
        **game,
        "roof": roof,
        "kickoff": iso,
        "kickoff_ct": kick,
        "day": day,
        "spread_label": live.get("spread_label"),
        "home_spread": live.get("home_spread", game.get("spread")),
        "spread": live.get("home_spread", game.get("spread")),
        "total": live.get("total", game.get("total")),
        "weather": weather,
        "wind_mph": None if weather is None else weather.get("wind_mph"),
        "completed": bool(live.get("completed") or str(live.get("status_state") or "").lower() in {"post", "final"}),
        "status_state": str(live.get("status_state") or game.get("status_state") or "").strip().lower() or (
            "post" if live.get("completed") else "pre"
        ),
    }


_OUT_BOARD = {"O", "OUT", "IR", "D", "PUP", "DOUBTFUL"}


def _drop_logged(payload: dict, players: list[dict], reason: str) -> None:
    """Take unavailable players off the published board and record why."""
    if not players:
        return
    drop_ids = {id(item) for item in players}
    payload["players"] = [player for player in (payload.get("players") or []) if id(player) not in drop_ids]
    log = payload.setdefault("roster_audit", {})
    rows = [{"name": player.get("name"), "team": player.get("team"), "status": player.get("injury_status"), "reason": reason} for player in players]
    log.setdefault("dropped_out", []).extend(rows)
    log["dropped_out_count"] = len(log["dropped_out"])
    for row in rows:
        print(f"sunday audit: dropped {row['name']} ({row['team']}) {reason}", flush=True)


def game_started(game: dict) -> bool:
    """True when ESPN says the game is no longer pre-kickoff (in progress or final)."""
    state = str(game.get("status_state") or "").strip().lower()
    if state:
        return state != "pre"
    return bool(game.get("completed"))


def _drop_started_board(payload: dict, game_id: str) -> None:
    """Take started or final games off the published board. War Room already skips board=False."""
    dropped = 0
    for player in payload.get("players") or []:
        if player.get("game") != game_id:
            continue
        for block in (player.get("stats") or {}).values():
            if not isinstance(block, dict) or not block.get("board"):
                continue
            block["board"] = False
            block["board_side"] = None
            dropped += 1
    if dropped:
        print(f"sunday audit: dropped {dropped} props from started game {game_id}", flush=True)


def audit(payload: dict) -> list[str]:
    """Empty means the file can publish.

    Out / IR / Doubtful leftovers are dropped and logged. They must not fail the run.
    """
    errors = []
    leftover = [player for player in payload.get("players") or [] if (player.get("injury_status") or "").upper() in _OUT_BOARD]
    if leftover:
        _drop_logged(payload, leftover, "status")
    names = {normalize_person(player["name"]) for player in payload.get("players") or []}
    if int(payload.get("week") or 9) == 9:
        gone = {normalize_person(required) for required in MUST_BE_GONE}
        still = [player for player in payload.get("players") or [] if normalize_person(player["name"]) in gone]
        if still:
            _drop_logged(payload, still, "must-be-gone")
            names = {normalize_person(player["name"]) for player in payload.get("players") or []}
    seen = {}
    qb_pass = {}
    qb1 = set(payload.get("qb1") or [])
    for player in payload.get("players") or []:
        key = (normalize_person(player["name"]), player.get("team"))
        if key in seen:
            errors.append(f"duplicate {player['name']} {player.get('team')}")
        seen[key] = player["name"]
        if player.get("pos") == "QB" and any(stat in (player.get("stats") or {}) for stat in ("pass_yds", "pass_att", "pass_td")):
            qb_pass.setdefault(player.get("team"), []).append(player["name"])
            if player["name"] not in qb1 and normalize_person(player["name"]) not in {normalize_person(item) for item in qb1}:
                errors.append(f"backup quarterback {player['name']} has pass volume")
    for team, qbs in qb_pass.items():
        if len(qbs) > 1:
            errors.append(f"{team} has more than one passing quarterback: {', '.join(qbs)}")
    for row in board_rows(payload.get("players") or [], qb1):
        if row["stat"] in {"anytime_td", "rush_td", "rec_td"} and row["side"] == "under":
            errors.append(f"touchdown under {row['player']} {row['stat']}")
        if row["stat"] == "pass_td" and row["side"] == "under" and row["line"] not in {1.5, 2.5}:
            errors.append(f"passing touchdown under on {row['line']}")
        if row["line"] is not None and abs(float(row["line"]) - round(float(row["line"]))) < 1e-6:
            errors.append(f"integer line {row['player']} {row['stat']} {row['line']}")
    for game in payload.get("games") or []:
        if game_started(game):
            _drop_started_board(payload, game["id"])
            print(f"sunday audit: skipping started or final game {game['id']}", flush=True)
            continue
        if game.get("day") != "sunday":
            continue
        if not game.get("roof"):
            errors.append(f"{game['id']} has no roof")
        if game.get("roof") not in INDOOR and not game.get("weather"):
            print(f"sunday audit: {game['id']} is outdoor without weather; sims will use neutral weather", flush=True)
        if not game.get("kickoff_ct"):
            errors.append(f"{game['id']} has no kickoff")
        if not game.get("spread_label"):
            print(f"sunday audit: {game['id']} has no spread label; sims will use the existing spread", flush=True)
    try:
        from hub.nfl_volume import clamp_volume_outliers
        warnings = clamp_volume_outliers(payload)
        log = payload.setdefault("roster_audit", {})
        log["volume_cap_warnings"] = warnings
    except Exception as exc:
        print(f"sunday audit: volume cap clamp skipped: {type(exc).__name__}: {exc}", flush=True)
    from hub.nfl_readiness import readiness_errors
    errors.extend(readiness_errors(payload, sims=False))
    return errors


def _num(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _hard(status: str | None) -> bool:
    text = (status or "").strip().lower()
    return text in HARD_OUT or "injured reserve" in text or text == "ir"


def _injuries(data_dir) -> list[dict]:
    try:
        result = fetch(
            "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries",
            data_dir=data_dir, source=ESPN_SOURCE, timeout=40, ttl_seconds=0,
        )
    except (SourceBlocked, SourceFetchError):
        return []
    payload = json.loads(result.body)
    rows = []
    for team in payload.get("injuries") or []:
        club = _club_name(team.get("displayName") or "")
        for item in team.get("injuries") or []:
            athlete = item.get("athlete") or {}
            name = athlete.get("displayName")
            if not name:
                continue
            details = item.get("details") if isinstance(item.get("details"), dict) else {}
            def _plain(value):
                if isinstance(value, dict):
                    value = value.get("description") or ""
                return " ".join(str(value or "").split()).strip()
            # shortComment is the recap; longComment is the writeup. Never mid-word slice.
            note = _plain(item.get("shortComment")) or _plain(item.get("longComment")) or _plain(details.get("detail"))
            rows.append({
                "name": name,
                "team": club,
                "espn_id": str(athlete.get("id") or ""),
                "status": item.get("status") or "",
                "note": note,
            })
    return rows


def _club_name(display: str) -> str:
    from hub.teams import NFL_TEAMS
    text = (display or "").lower()
    for abbr, names in NFL_TEAMS.items():
        if any(name in text for name in names):
            return _canon(abbr)
    return ""


def _depth_charts(data_dir):
    found = {}
    skill = {}
    for abbr in ESPN_TEAMS:
        url = f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{abbr.lower()}/depthcharts"
        try:
            result = fetch(url, data_dir=data_dir, source=ESPN_SOURCE, timeout=25, ttl_seconds=0)
        except (SourceBlocked, SourceFetchError):
            continue
        payload = json.loads(result.body)
        slots = {"QB": [], "RB": [], "WR": [], "TE": [], "OL": []}
        for chart in payload.get("depthchart") or []:
            if "WR" not in str(chart.get("name") or "") and chart.get("name") not in {None, "3WR 1TE"}:
                continue
            positions = chart.get("positions") or {}
            for key, pos in (("qb", "QB"), ("rb", "RB"), ("te", "TE")):
                for athlete in (positions.get(key) or {}).get("athletes") or []:
                    name = athlete.get("displayName")
                    if name and name not in slots[pos]:
                        slots[pos].append(name)
            wr_groups = []
            for key in ("wr1", "wr2", "wr3", "wr"):
                names = [athlete.get("displayName") for athlete in (positions.get(key) or {}).get("athletes") or [] if athlete.get("displayName")]
                if names:
                    wr_groups.append(names)
            for group in wr_groups:
                if group[0] not in slots["WR"]:
                    slots["WR"].append(group[0])
            for group in wr_groups:
                for name in group[1:]:
                    if name not in slots["WR"]:
                        slots["WR"].append(name)
            for key in ("lt", "lg", "c", "rg", "rt"):
                for athlete in (positions.get(key) or {}).get("athletes") or []:
                    name = athlete.get("displayName")
                    if name and name not in slots["OL"]:
                        slots["OL"].append(name)
        team = _canon(abbr)
        if slots["QB"]:
            found[team] = slots["QB"]
        if any(slots.values()):
            skill[team] = slots
    return found, skill


def _scoreboard(data_dir, season: int, week: int) -> dict:
    try:
        result = fetch(week_scoreboard_url(week, season), data_dir=data_dir, source=ESPN_SOURCE, timeout=30, ttl_seconds=0)
    except (SourceBlocked, SourceFetchError):
        return {}
    payload = json.loads(result.body)
    found = {}
    for event in payload.get("events") or []:
        comp = (event.get("competitions") or [{}])[0]
        teams = {}
        for side in comp.get("competitors") or []:
            abbr = _canon(((side.get("team") or {}).get("abbreviation") or ""))
            teams[side.get("homeAway")] = abbr
        if "home" not in teams or "away" not in teams:
            continue
        odds = (comp.get("odds") or [{}])[0]
        home_spread = _num(odds.get("spread"))
        favorite = None
        home_odds = odds.get("homeTeamOdds") or {}
        if home_odds.get("favorite") is True:
            favorite = teams["home"]
        elif home_odds.get("favorite") is False:
            favorite = teams["away"]
        details = str(odds.get("details") or "")
        label = _spread_label(details, favorite, home_spread, teams["home"], teams["away"])
        when = event.get("date") or comp.get("date")
        kick = _chicago(when)
        status = ((event.get("status") or comp.get("status") or {}).get("type")) or {}
        state = str(status.get("state") or "").strip().lower()
        found[f"{teams['away']}@{teams['home']}"] = {
            "kickoff": kick["iso"],
            "kickoff_ct": kick["label"],
            "spread_label": label,
            "home_spread": _home_spread(favorite, home_spread, teams["home"]),
            "total": _num(odds.get("overUnder")),
            "roof": None,
            "completed": bool(status.get("completed") or state in {"post", "final"}),
            "status_state": state,
        }
    return found


def _spread_label(details: str, favorite: str | None, spread, home: str, away: str) -> str | None:
    if favorite and spread is not None:
        number = abs(float(spread))
        return f"{favorite} -{number:.1f}"
    text = details.replace("−", "-").strip()
    if text and "-" in text:
        return text
    return None


def _home_spread(favorite: str | None, spread, home: str):
    if spread is None or favorite is None:
        return None
    number = abs(float(spread))
    return -number if favorite == home else number


def _chicago(stamp: str | None) -> dict:
    if not stamp:
        return {"iso": None, "label": None}
    text = stamp.replace("Z", "+00:00")
    moment = datetime.fromisoformat(text).astimezone(CHICAGO)
    hour = moment.hour % 12 or 12
    label = f"{moment.strftime('%a')} {hour}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'} CT"
    return {"iso": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "label": label}


def _day(iso: str | None) -> str:
    if not iso:
        return "unknown"
    moment = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(CHICAGO)
    if moment.weekday() == 6:
        return "sunday"
    if moment.weekday() == 0:
        return "monday"
    if moment.weekday() == 3:
        return "thursday"
    return moment.strftime("%A").lower()


def _weather(coord: dict, iso: str | None) -> dict | None:
    """Open-Meteo with retries, then the National Weather Service. A flaky feed must not sink the board."""
    import time as _time
    for attempt in range(3):
        try:
            found = _weather_om(coord, iso)
        except Exception:
            found = None
        if found:
            return found
        _time.sleep(3 * (attempt + 1))
    try:
        return _weather_nws(coord, iso)
    except Exception:
        return None


def _weather_nws(coord: dict, iso: str | None) -> dict | None:
    if not iso:
        return None
    import requests
    from hub.weather import forecast_from_nws
    moment = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    headers = {"User-Agent": "kong-hub (github.com/coolhvacleads-star/kong-hub)", "Accept": "application/geo+json"}
    point = requests.get(f"https://api.weather.gov/points/{coord['latitude']:.4f},{coord['longitude']:.4f}", headers=headers, timeout=25).json()
    props = point.get("properties") or {}
    hourly = requests.get(props["forecastHourly"], headers=headers, timeout=25).json()
    grid = {}
    if props.get("forecastGridData"):
        try:
            grid = requests.get(props["forecastGridData"], headers=headers, timeout=25).json()
        except Exception:
            grid = {}
    row = forecast_from_nws(hourly, grid, moment)
    if not row or row.get("temp_f") is None or row.get("wind_mph") is None:
        return None
    return {
        "temp_f": round(float(row["temp_f"])),
        "wind_mph": round(float(row["wind_mph"])),
        "gust_mph": None if row.get("wind_gust_mph") is None else round(float(row["wind_gust_mph"])),
        "precip_probability": row.get("precip_probability"),
        "source": "nws",
        "label": f"{round(float(row['temp_f']))}°F · {round(float(row['wind_mph']))} mph wind",
    }



def _weather_from_hourly(hourly: dict, moment) -> dict | None:
    """Kickoff hour plus the next three hours (a typical game window)."""
    times = hourly.get("time") or []
    if not times:
        return None
    kick = moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    # Build ISO hours in the same format as the feed (UTC, no offset).
    from datetime import timedelta
    keys = [(kick + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:00") for offset in range(4)]
    rows = []
    for key in keys:
        if key not in times:
            continue
        index = times.index(key)
        def at(name, i=index):
            values = hourly.get(name) or []
            return None if i >= len(values) else values[i]
        temp, wind = at("temperature_2m"), at("wind_speed_10m")
        if temp is None or wind is None:
            continue
        rows.append({
            "at": key + "Z",
            "temp_f": round(float(temp)),
            "wind_mph": round(float(wind)),
            "gust_mph": None if at("wind_gusts_10m") is None else round(float(at("wind_gusts_10m"))),
            "precip_probability": at("precipitation_probability"),
            "precip_in": at("precipitation"),
        })
    if not rows:
        return None
    kick_row = rows[0]
    late = rows[2:] or rows[-1:]
    def avg(name):
        vals = [float(r[name]) for r in late if r.get(name) is not None]
        return None if not vals else sum(vals) / len(vals)
    def peak(name):
        vals = [float(r[name]) for r in rows if r.get(name) is not None]
        return None if not vals else max(vals)
    wind_kick = float(kick_row["wind_mph"])
    wind_late = avg("wind_mph")
    wind_game = wind_kick if wind_late is None else round(0.4 * wind_kick + 0.6 * wind_late, 1)
    gust = peak("gust_mph")
    gust_late = avg("gust_mph")
    precip_p = peak("precip_probability")
    precip_in = peak("precip_in")
    wet = bool((precip_in or 0) >= 0.02 or (precip_p or 0) >= 50)
    rain_bit = ""
    if wet:
        rain_bit = f" · rain {int(precip_p or 0)}%"
        if precip_in:
            rain_bit += f" ({round(float(precip_in), 2)} in/hr)"
    late_bit = ""
    if wind_late is not None and abs(wind_late - wind_kick) >= 2:
        late_g = "" if gust_late is None else f" G{int(round(gust_late))}"
        late_bit = f", 2nd half {int(round(wind_late))}{late_g}"
    gust_bit = "" if kick_row.get("gust_mph") is None else f" G{int(round(kick_row['gust_mph']))}"
    return {
        "temp_f": kick_row["temp_f"],
        "wind_mph": int(round(wind_kick)),
        "wind_late_mph": None if wind_late is None else int(round(wind_late)),
        "wind_game_mph": wind_game,
        "gust_mph": None if gust is None else int(round(gust)),
        "gust_late_mph": None if gust_late is None else int(round(gust_late)),
        "precip_probability": precip_p,
        "precip_in": precip_in,
        "wet": wet,
        "hours": rows,
        "label": f"{kick_row['temp_f']}°F · {int(round(wind_kick))}{gust_bit} mph{late_bit}{rain_bit}",
    }


def _weather_om(coord: dict, iso: str | None) -> dict | None:
    if not iso:
        return None
    moment = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    try:
        result = fetch(
            open_meteo_url(coord["latitude"], coord["longitude"], moment),
            data_dir=coord["data_dir"], source="open-meteo", timeout=25, ttl_seconds=0,
        )
    except (SourceBlocked, SourceFetchError):
        return None
    payload = json.loads(result.body)
    return _weather_from_hourly(payload.get("hourly") or {}, moment)


def refresh_weather(pwa_data, data_dir, *, now: datetime | None = None, window_hours: float = 3.5) -> dict:
    """Re-pull the forecast for outdoor games kicking off within ~3 hours and stamp it.

    The sim ran on the forecast from the last full publish; when the new forecast moved a lot
    (8+ mph wind or 15+ F), the game gets weather_shift so the app can warn about it.
    """
    from pathlib import Path
    from hub.nfl_export import _coords
    pwa_data = Path(pwa_data)
    now = now or datetime.now(UTC)
    latest = json.loads((pwa_data / "latest.json").read_text())
    path = pwa_data / latest["file"]
    payload = json.loads(path.read_text())
    coords = _coords(data_dir)
    done = []
    for game in payload.get("games") or []:
        iso = game.get("kickoff")
        if not iso or game.get("completed") or (game.get("roof") or "outdoor") in INDOOR or not coords.get(game.get("home")):
            continue
        hours = (datetime.fromisoformat(iso.replace("Z", "+00:00")) - now).total_seconds() / 3600.0
        if not (-0.25 <= hours <= window_hours):
            continue
        fresh = _weather(coords[game["home"]], iso)
        if not fresh:
            continue
        if hours <= 3.5:
            try:
                fresh = merge_observed(fresh, observed_now(coords[game["home"]]))
            except Exception:
                pass
        fresh["checked_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        old = game.get("weather") or {}
        if old and (abs(float(old.get("wind_mph") or 0) - float(fresh["wind_mph"])) >= 8 or abs(float(old.get("temp_f") or 0) - float(fresh["temp_f"])) >= 15 or bool(fresh.get("wet")) != bool(old.get("wet"))):
            game["weather_shift"] = {"sim_used": old.get("label"), "now": fresh["label"]}
        game["weather"] = fresh
        game["wind_mph"] = fresh["wind_mph"]
        done.append({"game": game["id"], "was": old.get("label"), "now": fresh["label"]})
    if done:
        path.write_text(json.dumps(payload, separators=(",", ":")))
    return {"checked": done}


def observed_now(coord: dict) -> dict | None:
    """Latest station observation near the stadium (NWS), e.g. KDCA/KADW for Landover."""
    import requests
    headers = {"User-Agent": "kong-hub (github.com/coolhvacleads-star/kong-hub)", "Accept": "application/geo+json"}
    point = requests.get(f"https://api.weather.gov/points/{coord['latitude']:.4f},{coord['longitude']:.4f}", headers=headers, timeout=20).json()
    stations = requests.get(point["properties"]["observationStations"], headers=headers, timeout=20).json()
    for feature in (stations.get("features") or [])[:3]:
        sid = feature["properties"]["stationIdentifier"]
        try:
            obs = requests.get(f"https://api.weather.gov/stations/{sid}/observations/latest", headers=headers, timeout=20).json()["properties"]
        except Exception:
            continue
        def val(key, factor=1.0):
            v = (obs.get(key) or {}).get("value")
            return None if v is None else float(v) * factor
        temp_c = val("temperature")
        text = str(obs.get("textDescription") or "")
        rain_mm = val("precipitationLastHour")
        if temp_c is None and not text:
            continue
        wet = bool((rain_mm or 0) > 0 or any(word in text.lower() for word in ("rain", "shower", "drizzle", "thunder", "snow", "sleet")))
        return {
            "station": sid,
            "observed_at": obs.get("timestamp"),
            "temp_f": None if temp_c is None else round(temp_c * 9 / 5 + 32),
            "wind_mph": None if val("windSpeed") is None else round(val("windSpeed") * 0.621371),
            "gust_mph": None if val("windGust") is None else round(val("windGust") * 0.621371),
            "precip_last_hour_in": None if rain_mm is None else round(rain_mm / 25.4, 2),
            "text": text,
            "wet": wet,
        }
    return None


def merge_observed(forecast: dict, observed: dict | None) -> dict:
    """Kickoff forecast plus what the station sees right now. Rain on the ground beats a low rain chance."""
    if not observed:
        return forecast
    out = dict(forecast)
    out["observed"] = observed
    if observed.get("wet"):
        out["wet"] = True
        out["precip_probability"] = max(float(out.get("precip_probability") or 0), 80.0)
    for key in ("wind_mph", "gust_mph"):
        if observed.get(key) is not None and float(observed[key]) > float(out.get(key) or 0):
            out[key] = observed[key]
    out["label"] = f"{out['temp_f']}°F · {out['wind_mph']} mph wind" + (" · rain" if out.get("wet") else "")
    return out
