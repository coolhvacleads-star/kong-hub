"""Kansas FanDuel and RotoWire DraftKings props. No login and no paid feed.

A live pull is tried first. FanDuel events are filtered to the same NFL week
the rest of the hub is on (Week 13 until after Monday Night Football). If the
live pull is thin, a snapshot for that same week is used when one exists.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

from hub.db import insert_prop_line
from hub.nfl_roster import normalize_person
from hub.util import utcnow

FD_BASE = "https://sbapi.ks.sportsbook.fanduel.com/api"
FD_KEY = "FhMFpcPWXMeyZxOx"
ROTO = "https://www.rotowire.com/betting/nfl/player-props.php"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/130 Safari/537.36"}
FD_TABS = ("passing-props", "rushing-props", "receiving-props", "td-scorer-props")
STAT_MAP = {
    "Passing Yds": "pass_yds",
    "Passing TDs": "pass_td",
    "Completions": "completions",
    "Pass Completions": "completions",
    "Rushing Yds": "rush_yds",
    "Receiving Yds": "rec_yds",
    "Total Receptions": "receptions",
}
ROTO_MAP = {
    "passyds": "pass_yds",
    "passtd": "pass_td",
    "comp": "completions",
    "rushyds": "rush_yds",
    "recs": "receptions",
    "recyds": "rec_yds",
    "anytd": "anytime_td",
}
SKIP_DK = {"BUF", "MIN", "JAX", "BAL"}
FULL_NAME = {
    "arizona cardinals": "ARI", "atlanta falcons": "ATL", "baltimore ravens": "BAL", "buffalo bills": "BUF",
    "carolina panthers": "CAR", "chicago bears": "CHI", "cincinnati bengals": "CIN", "cleveland browns": "CLE",
    "dallas cowboys": "DAL", "denver broncos": "DEN", "detroit lions": "DET", "green bay packers": "GB",
    "houston texans": "HOU", "indianapolis colts": "IND", "jacksonville jaguars": "JAX", "kansas city chiefs": "KC",
    "las vegas raiders": "LV", "los angeles chargers": "LAC", "los angeles rams": "LAR", "miami dolphins": "MIA",
    "minnesota vikings": "MIN", "new england patriots": "NE", "new orleans saints": "NO", "new york giants": "NYG",
    "new york jets": "NYJ", "philadelphia eagles": "PHI", "pittsburgh steelers": "PIT", "seattle seahawks": "SEA",
    "san francisco 49ers": "SF", "tampa bay buccaneers": "TB", "tennessee titans": "TEN", "washington commanders": "WSH",
}
ABBR = {
    "ARI": "ARI", "ATL": "ATL", "BAL": "BAL", "BUF": "BUF", "CAR": "CAR", "CHI": "CHI", "CIN": "CIN", "CLE": "CLE",
    "DAL": "DAL", "DEN": "DEN", "DET": "DET", "GB": "GB", "HOU": "HOU", "IND": "IND", "JAX": "JAX", "JAC": "JAX",
    "KC": "KC", "LV": "LV", "LAC": "LAC", "LAR": "LAR", "MIA": "MIA", "MIN": "MIN", "NE": "NE", "NO": "NO",
    "NYG": "NYG", "NYJ": "NYJ", "PHI": "PHI", "PIT": "PIT", "SEA": "SEA", "SF": "SF", "TB": "TB", "TEN": "TEN",
    "WSH": "WSH", "WAS": "WSH",
}


def snapshot_path(season: int = 2026, week: int | None = None) -> Path:
    """Week-specific snapshot only. Never reuse another week's file."""
    if week is None:
        raise ValueError("snapshot_path requires a week")
    return Path(__file__).resolve().parents[2] / "pwa" / "data" / f"dk-fd-week-{int(season)}-{int(week):02d}.json"


def _board_dirs(data_dir) -> list[Path]:
    roots: list[Path] = []
    if data_dir:
        folder = Path(data_dir)
        roots.extend([folder, folder / "pwa" / "data", folder.parent / "pwa" / "data"])
    roots.append(Path(__file__).resolve().parents[2] / "pwa" / "data")
    seen: list[Path] = []
    for folder in roots:
        if folder not in seen:
            seen.append(folder)
    return seen


def _parse_iso(value) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


def _chicago():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/Chicago")
    except Exception:
        return timezone(timedelta(hours=-6))


def _slate_dates(kickoffs: list[datetime]) -> set[date]:
    zone = _chicago()
    return {kick.astimezone(zone).date() for kick in kickoffs}


def event_on_slate(open_date: str, kickoffs: list[datetime]) -> bool:
    """True when the FanDuel event's start falls on a kickoff date in Chicago time."""
    event = _parse_iso(open_date)
    if event is None or not kickoffs:
        return False
    return event.astimezone(_chicago()).date() in _slate_dates(kickoffs)


def resolve_books_week(conn, data_dir, season: int = 2026, week: int | None = None) -> int | None:
    """Use the week the caller passed, else the hub's current week. Does not change rollover."""
    if week:
        return int(week)
    if conn is not None:
        try:
            from hub.nfl_sim import current_week
            live = current_week(conn, season)
            if live:
                return int(live)
        except Exception:
            pass
    for folder in _board_dirs(data_dir):
        latest = folder / "latest.json"
        if not latest.exists():
            continue
        try:
            blob = json.loads(latest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if int(blob.get("season") or 0) == int(season) and blob.get("week"):
            return int(blob["week"])
    return None


def slate_kickoffs(data_dir, season: int, week: int) -> list[datetime]:
    """Kickoff times for this hub week, from the week board or the ESPN scoreboard."""
    if not week:
        return []
    for folder in _board_dirs(data_dir):
        path = folder / f"week-{int(season)}-{int(week):02d}.json"
        if not path.exists():
            continue
        kicks = _kickoffs_from_week_file(path)
        if kicks:
            return kicks
    return _kickoffs_from_espn(season, week)


def _kickoffs_from_week_file(path: Path) -> list[datetime]:
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    kicks = []
    for game in blob.get("games") or []:
        stamp = _parse_iso(game.get("kickoff") or game.get("kickoff_utc") or game.get("start") or game.get("datetime"))
        if stamp:
            kicks.append(stamp)
    return kicks


def _kickoffs_from_espn(season: int, week: int) -> list[datetime]:
    try:
        from hub.sources.espn import week_scoreboard_url
        body = _get_json(week_scoreboard_url(int(week), int(season)))
    except Exception:
        return []
    kicks = []
    for event in body.get("events") or []:
        stamp = _parse_iso(event.get("date") or event.get("startDate"))
        if stamp:
            kicks.append(stamp)
    return kicks


def american(value) -> int | None:
    """'-111' and '+140' become integers. A blank or zero stays empty."""
    if value is None:
        return None
    text = str(value).strip().replace("−", "-").replace("+", "")
    if text in {"", "-", "None", "null"}:
        return None
    try:
        number = int(round(float(text)))
    except ValueError:
        return None
    return None if number == 0 else number


def team_abbr(text: str) -> str:
    raw = (text or "").strip()
    key = ABBR.get(raw.upper().replace(".", ""))
    if key:
        return key
    return FULL_NAME.get(re.sub(r"\s+", " ", raw.lower()), "")


def refresh(conn, data_dir, *, season: int = 2026, week: int | None = None) -> dict:
    """Pull both books for the hub's current week and store priced rows."""
    week = resolve_books_week(conn, data_dir, season, week)
    payload, source = load_props(data_dir=data_dir, season=season, week=week)
    stored = _store(conn, payload, source)
    conn.commit()
    streaks = {"skipped": True}
    try:
        from hub.streaks import publish_streaks
        streaks = publish_streaks(conn, week=week or 0, season=season, data_dir=data_dir)
    except Exception as exc:
        streaks = {"error": type(exc).__name__ + ": " + str(exc)}
    fd_games = [name for name in (payload.get("games") or []) if name]
    return {
        "source": source,
        "fetched_at": payload.get("fetched_at"),
        "props": len(payload.get("props") or []),
        "stored": stored,
        "season": season,
        "week": week,
        "fd_games": len(fd_games),
        "fd_game_names": fd_games,
        "streaks": streaks,
    }


_CACHE: tuple[dict, str] | None = None


def load_props(data_dir=None, season: int = 2026, week: int | None = None) -> tuple[dict, str]:
    global _CACHE
    key = (int(season), None if week is None else int(week))
    if _CACHE is not None:
        cached_key, payload, source = _CACHE
        # offers_for_week may call with no week after refresh already filled this season.
        if cached_key == key or (week is None and cached_key[0] == int(season) and cached_key[1] is not None):
            return payload, source
    live = _live(data_dir=data_dir, season=season, week=week)
    if _priced(live) >= 400:
        _CACHE = (key, live, "live")
        return live, "live"
    cached = _read_snapshot(season, week) if week else {"props": [], "games": []}
    if cached.get("book_of_record") or _priced(cached) >= 400:
        _CACHE = (key, cached, "snapshot")
        return cached, "snapshot"
    payload = live or {"props": [], "games": []}
    _CACHE = (key, payload, "live" if _priced(payload) else "empty")
    return payload, _CACHE[2]


def stamp_engine(engine: dict, offers: dict) -> None:
    """Attach the average posted rush and receiving line so the sim can blend role."""
    for side in (engine.get("away"), engine.get("home")):
        if not isinstance(side, dict):
            continue
        team = side.get("team")
        for player in side.get("players") or []:
            name = normalize_person(player.get("name") or "")
            rush = _posted_lines(offers, name, team, "rush_yds")
            rec = _posted_lines(offers, name, team, "rec_yds")
            if rush:
                player["bookRush"] = round(sum(rush) / len(rush), 2)
            if rec:
                player["bookRec"] = round(sum(rec) / len(rec), 2)
            catches = _posted_lines(offers, name, team, "receptions")
            if catches:
                player["bookRecs"] = round(sum(catches) / len(catches), 2)
            passing = _posted_lines(offers, name, team, "pass_yds")
            if passing:
                player["bookPass"] = round(sum(passing) / len(passing), 2)
            comps = _posted_lines(offers, name, team, "completions")
            if comps:
                player["bookComp"] = round(sum(comps) / len(comps), 2)
            pass_td = _posted_lines(offers, name, team, "pass_td")
            if pass_td:
                player["bookPassTd"] = round(sum(pass_td) / len(pass_td), 2)
            td_price = _posted_over(offers, name, team, "pass_td")
            if td_price is not None:
                player["td_over"] = td_price
            touchdown = _posted_td(offers, name, team)
            if touchdown is not None:
                player["bookTd"] = touchdown
            td_yes_prices = [int(o["yes"]) for o in (offers.get((name, team, "anytime_td")) or {}).values() if o.get("yes") is not None]
            if td_yes_prices:
                player["any_yes"] = round(sum(td_yes_prices) / len(td_yes_prices))


def _posted_td(offers: dict, name: str, team: str) -> float | None:
    from hub.odds import devig_one_sided
    slot = offers.get((name, team, "anytime_td")) or {}
    fair = []
    for offer in slot.values():
        if offer.get("yes") is not None:
            fair.append(devig_one_sided(int(offer["yes"]), 0.30))
    if not fair:
        return None
    return round(sum(fair) / len(fair), 4)


def _posted_over(offers: dict, name: str, team: str, stat: str):
    slot = offers.get((name, team, stat)) or {}
    prices = [offer.get("over") for offer in slot.values() if offer.get("over") is not None]
    if not prices:
        return None
    # Average the implied probabilities, never the American prices: FD +102 and DK -111 average to "-4", which is not
    # a price and made a 1.15-TD QB (Ward) project 0.44 passing TDs.
    probs = []
    for price in prices:
        price = float(price)
        if -100 < price < 100:
            continue
        probs.append(100.0 / (price + 100.0) if price > 0 else -price / (-price + 100.0))
    if not probs:
        return None
    prob = sum(probs) / len(probs)
    prob = min(max(prob, 0.01), 0.99)
    return int(round(100.0 * (1.0 - prob) / prob)) if prob < 0.5 else -int(round(100.0 * prob / (1.0 - prob)))


def _posted_lines(offers: dict, name: str, team: str, stat: str) -> list[float]:
    slot = offers.get((name, team, stat)) or {}
    lines = []
    for offer in slot.values():
        if offer.get("line") is not None and stat != "anytime_td":
            lines.append(float(offer["line"]))
    return lines


def offers_for_week(players: list[dict]) -> dict:
    """Map (normalized name, team, stat) to {'dk': offer, 'fd': offer}."""
    payload, _source = load_props()
    index = _player_index(players)
    found: dict[tuple, dict] = {}
    for prop in payload.get("props") or []:
        stat = prop.get("stat")
        if not stat:
            continue
        offer = _clean_offer(prop)
        if offer is None:
            continue
        for team, name in _match_names(prop, index):
            key = (name, team, stat)
            slot = found.setdefault(key, {})
            slot[offer["book"]] = offer
    return found


def apply_shop(block: dict, slot: dict, stat: str) -> None:
    """Write both books and the highest-EV side onto one stat block."""
    cleaned = {}
    for book, offer in (slot or {}).items():
        cleaned[book] = {key: offer.get(key) for key in ("line", "over", "under", "yes") if offer.get(key) is not None}
    if cleaned:
        block["books"] = cleaned
    picked = shop(block.get("q") or [], slot, stat)
    if picked is None:
        return
    block["line"] = picked["line"]
    block["best_book"] = picked["book"]
    block["line_source"] = "live"
    block["board"] = True
    block["board_side"] = "yes" if stat == "anytime_td" else picked["side"]
    offer = picked["offer"]
    if stat == "anytime_td":
        block["over"] = offer.get("yes")
        block["under"] = None
    else:
        block["over"] = offer.get("over")
        block["under"] = offer.get("under")
    floors = {"pass_yds": 169.5, "rush_yds": 18.5, "rec_yds": 19.5, "receptions": 2.5}
    if stat in floors and float(picked["line"]) + 1e-9 < floors[stat]:
        block["board"] = False
        block["board_side"] = None


def shop(quantiles: list[float], books: dict, stat: str) -> dict | None:
    """Highest real EV across DK and FD. Anytime TD is yes-only."""
    if not quantiles or not books:
        return None
    best = None
    for book, offer in books.items():
        if stat == "anytime_td":
            price = offer.get("yes")
            if price is None:
                continue
            prob = _probs(quantiles, 0.5)
            ev = _ev(prob["over"], price, 0)
            row = {"ev": ev, "side": "yes", "book": book.upper(), "line": 0.5, "offer": offer}
            if best is None or ev > best["ev"]:
                best = row
            continue
        line = offer.get("line")
        if line is None:
            continue
        prob = _probs(quantiles, float(line))
        for side, price in (("over", offer.get("over")), ("under", offer.get("under"))):
            if price is None:
                continue
            win = prob["over"] if side == "over" else prob["under"]
            ev = _ev(win, price, prob["push"])
            row = {"ev": ev, "side": side, "book": book.upper(), "line": float(line), "offer": offer}
            if best is None or ev > best["ev"]:
                best = row
    return best


def _priced(payload: dict | None) -> int:
    if not payload:
        return 0
    count = 0
    for prop in payload.get("props") or []:
        if prop.get("over") is not None or prop.get("yes") is not None:
            count += 1
    return count


def _read_snapshot(season: int = 2026, week: int | None = None) -> dict:
    if week is None:
        return {"props": [], "games": []}
    path = snapshot_path(season, week)
    if not path.exists():
        return {"props": [], "games": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _live(data_dir=None, season: int = 2026, week: int | None = None) -> dict:
    try:
        events = _get_json(
            f"{FD_BASE}/content-managed-page?page=CUSTOM&customPageId=nfl&_ak={FD_KEY}&timezone=America/Chicago"
        )["attachments"]["events"]
    except (requests.RequestException, KeyError, TypeError, ValueError):
        events = {}
    kickoffs = slate_kickoffs(data_dir, season, week) if week else []
    games = {}
    game_dates = {}
    for event in events.values():
        opened = str(event.get("openDate") or "")
        if kickoffs and event_on_slate(opened, kickoffs):
            event_id = event.get("eventId") or event.get("id")
            if not event_id:
                continue
            games[event_id] = event.get("name") or ""
            stamp = _parse_iso(opened)
            if stamp:
                game_dates[event_id] = stamp.astimezone(_chicago()).date().isoformat()
    props = []
    jobs = [(eid, tab) for eid in games for tab in FD_TABS]
    if jobs:
        with ThreadPoolExecutor(8) as pool:
            for eid, markets in pool.map(lambda job: _fd_tab(*job), jobs):
                rows = _fd_markets(games.get(eid) or "", markets)
                day = game_dates.get(eid)
                if day:
                    for row in rows:
                        row.setdefault("game_date", day)
                props.extend(rows)
    props.extend(_dk_rotowire())
    return {
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "games": list(games.values()),
        "props": props,
        "week": week,
        "season": season,
    }


def _fd_tab(event_id: str, tab: str):
    try:
        body = _get_json(
            f"{FD_BASE}/event-page?_ak={FD_KEY}&eventId={event_id}&tab={tab}&useCombinedTouchdownsVirtualMarket=true"
        )
        return event_id, (body.get("attachments") or {}).get("markets") or {}
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return event_id, {}


def _fd_markets(game: str, markets: dict) -> list[dict]:
    rows = []
    for market in markets.values():
        name = market.get("marketName") or ""
        if name in {"Any Time Touchdown Scorer", "Anytime Touchdown Scorer"}:
            for runner in market.get("runners") or []:
                price = _fd_price(runner)
                if price is None:
                    continue
                rows.append({"book": "fd", "game": game, "player": runner.get("runnerName"), "stat": "anytime_td", "line": 0.5, "yes": price})
            continue
        matched = re.match(r"(.+) - (.+)$", name)
        if not matched or matched.group(2) not in STAT_MAP:
            continue
        offer = {"book": "fd", "game": game, "player": matched.group(1), "stat": STAT_MAP[matched.group(2)]}
        for runner in market.get("runners") or []:
            label = runner.get("runnerName") or ""
            price = _fd_price(runner)
            if label.endswith("Over"):
                offer["over"] = price
                offer["line"] = runner.get("handicap")
            elif label.endswith("Under"):
                offer["under"] = price
                offer["line"] = runner.get("handicap")
        if offer.get("line") is not None:
            rows.append(offer)
    return rows


def _fd_price(runner: dict):
    odds = ((runner.get("winRunnerOdds") or {}).get("americanDisplayOdds") or {}).get("americanOdds")
    return american(odds)


def _dk_rotowire() -> list[dict]:
    try:
        text = requests.get(ROTO, headers=UA, timeout=25).text
    except requests.RequestException:
        return []
    decoder = json.JSONDecoder()
    rows = []
    for match in re.finditer(r"data:\s*\[", text):
        try:
            parsed, _end = decoder.raw_decode(text[match.end() - 1:])
        except json.JSONDecodeError:
            continue
        rows.extend(row for row in parsed if isinstance(row, dict) and row.get("name"))
    props = []
    seen = set()
    for row in rows:
        team = team_abbr(str(row.get("team") or ""))
        if team in SKIP_DK:
            continue
        for key, stat in ROTO_MAP.items():
            raw = row.get("draftkings_" + key)
            if raw in (None, "", "-") or (row.get("name"), stat) in seen:
                continue
            seen.add((row.get("name"), stat))
            offer = {
                "book": "dk",
                "game": f"{row.get('team') or ''} {row.get('opp') or ''}".strip(),
                "team": team,
                "player": row.get("name"),
                "stat": stat,
            }
            if stat == "anytime_td":
                price = american(raw)
                if price is None:
                    continue
                offer.update(line=0.5, yes=price)
            else:
                try:
                    offer["line"] = float(raw)
                except (TypeError, ValueError):
                    continue
                offer["over"] = american(row.get("draftkings_" + key + "Over"))
                offer["under"] = american(row.get("draftkings_" + key + "Under"))
            props.append(offer)
    return props


def _get_json(url: str) -> dict:
    response = requests.get(url, headers=UA, timeout=20)
    response.raise_for_status()
    return response.json()


def _clean_offer(prop: dict) -> dict | None:
    book = "fd" if str(prop.get("book") or "").lower().startswith("f") else "dk"
    line = prop.get("line")
    try:
        line = None if line is None else float(line)
    except (TypeError, ValueError):
        line = None
    offer = {
        "book": book,
        "line": line,
        "over": american(prop.get("over")),
        "under": american(prop.get("under")),
        "yes": american(prop.get("yes")),
    }
    if offer["yes"] is None and offer["over"] is None and offer["under"] is None:
        return None
    return offer


def _player_index(players: list[dict]) -> dict:
    index = {}
    for player in players:
        team = team_abbr(player.get("team") or "")
        name = normalize_person(player.get("name") or "")
        if team and name:
            index.setdefault((name, team), player["name"])
    return index


def _match_names(prop: dict, index: dict) -> list[tuple[str, str]]:
    name = normalize_person(prop.get("player") or "")
    if not name:
        return []
    team = team_abbr(str(prop.get("team") or ""))
    if not team:
        game = str(prop.get("game") or "")
        first = re.split(r"[\s@]+", game.strip())[0] if game.strip() else ""
        team = team_abbr(first)
    if team and (name, team) in index:
        return [(team, name)]
    teams = _game_teams(str(prop.get("game") or ""))
    hits = [(club, name) for club in teams if (name, club) in index]
    if len(hits) == 1:
        return hits
    return []


def _game_teams(game: str) -> list[str]:
    if "@" in game and not re.match(r"^[A-Z]{2,3}\b", game):
        left, right = game.split("@", 1)
        found = [team_abbr(left), team_abbr(right)]
        return [team for team in found if team]
    tokens = [team_abbr(part) for part in re.split(r"[\s@]+", game) if part.strip()]
    return [team for team in tokens if team]


def _store(conn, payload: dict, source: str) -> int:
    stamp = utcnow()
    stored = 0
    for prop in payload.get("props") or []:
        offer = _clean_offer(prop)
        if offer is None or not prop.get("player") or not prop.get("stat"):
            continue
        over = offer["yes"] if prop.get("stat") == "anytime_td" else offer["over"]
        under = None if prop.get("stat") == "anytime_td" else offer["under"]
        if over is None and under is None:
            continue
        book = "fanduel" if offer["book"] == "fd" else "draftkings"
        if insert_prop_line(
            conn,
            sport="nfl",
            game_id=None,
            game_label=prop.get("game"),
            game_date=prop.get("game_date") or None,
            player_id=None,
            player_name=prop.get("player"),
            stat=prop.get("stat"),
            book=book,
            line=offer["line"] if offer["line"] is not None else 0.5,
            over_price=over,
            under_price=under,
            captured_at=stamp,
            source=source,
            fetched_at=stamp,
            capture_slot="close",
        ):
            stored += 1
    return stored


def _probs(quantiles: list[float], line: float) -> dict:
    under_at = -1
    le_at = -1
    for index, value in enumerate(quantiles):
        if value < line:
            under_at = index
        if value <= line:
            le_at = index
    under = 0.0 if under_at < 0 else under_at / 100.0
    le = 0.0 if le_at < 0 else le_at / 100.0
    return {"over": max(0.0, 1.0 - le), "under": under, "push": max(0.0, le - under)}


def _ev(win: float, odds: int, push: float) -> float:
    decimal = 1 + odds / 100 if odds > 0 else 1 + 100 / abs(odds)
    loss = max(0.0, 1 - win - push)
    return win * (decimal - 1) - loss
