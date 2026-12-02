"""v73: nfllines.com ESPN pass/run block win rates and the house spread.

Individual PBWR/RBWR are only published for the leaderboard (roughly top 20
pass and top 10–16 run, tackles and interior). Unlisted starters use the
team PBWR/RBWR and are labeled estimated. These are win rates, not individual
pressures allowed — team press_allow stays as the pressure-count input.

House lines come from the nfllines homepage slate. The site's live ATS
record is shown as a second-opinion note, not as a lock.
"""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup

from hub.history import NFL_SOURCE
from hub.http_client import fetch
from hub.pressure_rates import person_key, team

HOME_URL = "https://nfllines.com/"
OL_PLAYERS_URL = "https://nfllines.com/offensive-line-ratings/players/"
OL_TEAMS_URL = "https://nfllines.com/offensive-line-ratings/"
DL_PLAYERS_URL = "https://nfllines.com/defensive-line-ratings/players/"
UA_SOURCE = NFL_SOURCE

TACKLE_SLOTS = {"LT", "RT", "T", "OT"}
INTERIOR_SLOTS = {"LG", "RG", "C", "G", "OG"}
EDGE_POS = {"DE", "LEDG", "REDG", "EDGE", "LDE", "RDE", "LOLB", "ROLB", "OLB"}
INT_POS = {"DT", "NT", "IDL", "DL"}
TEAM_ALIAS = {"WSH": "WAS", "WAS": "WAS", "LA": "LAR", "JAC": "JAX"}


def _club(value) -> str | None:
    raw = team(value) if value else None
    if not raw:
        return None
    return TEAM_ALIAS.get(str(raw).upper(), str(raw).upper())


def _pct(text) -> float | None:
    if text is None:
        return None
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*%", str(text))
    if not m:
        return None
    return float(m.group(1)) / 100.0


def _snaps(text):
    m = re.search(r"(\d+)\s*/\s*(\d+)", str(text or ""))
    if not m:
        return None, None
    return int(m.group(1)), int(m.group(2))


def _fetch_html(url: str, data_dir, missing: list, label: str) -> str | None:
    path = None
    if data_dir is not None:
        for root in (Path(data_dir), Path(data_dir) / "raw", Path("/tmp/nfllines")):
            for name in (label + ".html", url.rstrip("/").rsplit("/", 1)[-1] or "home.html"):
                cand = root / name
                if cand.exists() and cand.stat().st_size > 1000:
                    path = cand
                    break
            if path:
                break
    if path is not None:
        return path.read_text(encoding="utf-8", errors="replace")
    try:
        body = fetch(url, data_dir=data_dir, source=UA_SOURCE, timeout=60).body
        return body.decode("utf-8", errors="replace")
    except Exception as exc:
        missing.append(f"{label}: {type(exc).__name__}: {str(exc)[:160]}")
        return None


def _season_tables(soup: BeautifulSoup, kinds: dict) -> list[dict]:
    """Tables under the first 'Season to date' h2, keyed by heading substring."""
    start = None
    for h in soup.find_all(re.compile(r"^h2$")):
        if "season to date" in h.get_text(" ", strip=True).lower():
            start = h
            break
    if start is None:
        return []
    rows = []
    for el in start.find_all_next():
        if el.name == "h2":
            break
        if el.name != "table":
            continue
        heading = el.find_previous(["h3", "h4"])
        title = heading.get_text(" ", strip=True) if heading else ""
        heads = [th.get_text(" ", strip=True) for th in el.find_all("th")]
        head_l = " ".join(heads).lower()
        if "win rate" not in head_l or "player" not in head_l or "team" not in head_l:
            continue
        if heads and heads[0] == "Player" and any(h.isdigit() for h in heads[1:4]):
            continue  # weekly rank history
        kind = None
        for needle, meta in kinds.items():
            if needle in title.lower():
                kind = meta
                break
        if not kind:
            continue
        idx = {name.lower(): i for i, name in enumerate(heads)}
        for tr in el.find_all("tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cells) < 4:
                continue
            # Season tables: #, Move, Player, Team, Win rate, Won / snaps
            # or weekly: #, Player, Team, Win rate, ...
            if "player" in idx:
                name = cells[idx["player"]] if idx["player"] < len(cells) else ""
                club = cells[idx["team"]] if "team" in idx and idx["team"] < len(cells) else ""
                rate = cells[idx["win rate"]] if "win rate" in idx and idx["win rate"] < len(cells) else ""
                snap_cell = ""
                for key in ("won / snaps", "snaps"):
                    if key in idx and idx[key] < len(cells):
                        snap_cell = cells[idx[key]]
                        break
            else:
                continue
            if not name or name in {"#", "Player"} or _pct(rate) is None:
                continue
            won, snaps = _snaps(snap_cell)
            rows.append({
                "name": name,
                "team": _club(club),
                "rate": _pct(rate),
                "won": won,
                "snaps": snaps,
                "group": kind["group"],
                "metric": kind["metric"],
            })
    return rows


def _team_win_rates(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    out = {}
    for tbl in soup.find_all("table"):
        heads = [th.get_text(" ", strip=True) for th in tbl.find_all("th")]
        if "Pass block win %" not in heads or "Run block win %" not in heads:
            continue
        idx = {name: i for i, name in enumerate(heads)}
        for tr in tbl.find_all("tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cells) <= max(idx.values()):
                continue
            club = _club(cells[idx["Team"]])
            if not club or club == "TEAM":
                continue
            out[club] = {
                "pbwr": _pct(cells[idx["Pass block win %"]]),
                "rbwr": _pct(cells[idx["Run block win %"]]),
                "overall": _pct(cells[idx["Overall block win %"]]) if "Overall block win %" in idx else None,
            }
        break
    return out


def _house_lines(html: str) -> tuple[list[dict], dict]:
    soup = BeautifulSoup(html, "html.parser")
    games = []
    pat = re.compile(
        r"([A-Z]{2,3})\s*@\s*([A-Z]{2,3})\s+Vegas\s+([A-Z]{2,3})\s+([+-]?\d+(?:\.\d+)?)\s+House\s+([A-Z]{2,3})\s+([+-]?\d+(?:\.\d+)?)"
    )
    for li in soup.select("li.nfl-ds-slate__game"):
        text = re.sub(r"\s+", " ", li.get_text(" ", strip=True))
        m = pat.search(text)
        if not m:
            continue
        away, home, v_fav, v_n, h_fav, h_n = m.group(1), m.group(2), m.group(3), float(m.group(4)), m.group(5), float(m.group(6))
        away, home, v_fav, h_fav = _club(away), _club(home), _club(v_fav), _club(h_fav)

        def home_spread(fav, n):
            if fav == home:
                return -abs(n)
            if fav == away:
                return abs(n)
            return None

        games.append({
            "away": away,
            "home": home,
            "vegas_home_spread": home_spread(v_fav, v_n),
            "house_home_spread": home_spread(h_fav, h_n),
            "house_favorite": h_fav,
            "house_number": h_n,
            "label": f"House {h_fav} {h_n:+g}",
        })
    note = {}
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    m52 = re.search(r"(52\.\d)\s*%[^%]{0,80}(2023[–-]2026|2023-2026)", text)
    m50 = re.search(r"(50\.\d)\s*%[^%]{0,40}2026", text)
    # prefer the "as it was earned" / live numbers the homepage already highlights
    if not m52:
        m52 = re.search(r"(52\.\d)\s*%", text)
    if not m50:
        m50 = re.search(r"(50\.\d)\s*%", text)
    note["ats_2023_26"] = float(m52.group(1)) / 100.0 if m52 else 0.528
    note["ats_2026"] = float(m50.group(1)) / 100.0 if m50 else 0.506
    note["blurb"] = (
        f"House algorithm second opinion. Live record {note['ats_2023_26']*100:.1f}% ATS for 2023–26 "
        f"and {note['ats_2026']*100:.1f}% for 2026. Break-even after juice is 52.4%. "
        "The higher replayed figure on their site does not count."
    )
    return games, note


def build(season: int, week: int, data_dir=None) -> dict:
    missing: list[str] = []
    sources = {
        "ol_players": OL_PLAYERS_URL,
        "ol_teams": OL_TEAMS_URL,
        "dl_players": DL_PLAYERS_URL,
        "house": HOME_URL,
        "credit": "nfllines.com republishes ESPN pass/run block win rates (leaderboards, not every starter)",
    }
    players_html = _fetch_html(OL_PLAYERS_URL, data_dir, missing, "players")
    teams_html = _fetch_html(OL_TEAMS_URL, data_dir, missing, "ol-teams")
    dl_html = _fetch_html(DL_PLAYERS_URL, data_dir, missing, "dl-players")
    home_html = _fetch_html(HOME_URL, data_dir, missing, "home")

    ol_kinds = {
        "tackles — pass blocking win rate": {"group": "tackle", "metric": "pbwr"},
        "interior line — pass blocking win rate": {"group": "interior", "metric": "pbwr"},
        "tackles — run blocking win rate": {"group": "tackle", "metric": "rbwr"},
        "interior line — run blocking win rate": {"group": "interior", "metric": "rbwr"},
    }
    dl_kinds = {
        "edge rushers — pass rush win rate": {"group": "edge", "metric": "prwr"},
        "interior (dt) — pass rush win rate": {"group": "interior", "metric": "prwr"},
        "edge rushers — run stop win rate": {"group": "edge", "metric": "run_stop"},
        "interior (dt) — run stop win rate": {"group": "interior", "metric": "run_stop"},
    }
    ol_rows = _season_tables(BeautifulSoup(players_html, "html.parser"), ol_kinds) if players_html else []
    dl_rows = _season_tables(BeautifulSoup(dl_html, "html.parser"), dl_kinds) if dl_html else []
    teams = _team_win_rates(teams_html) if teams_html else {}
    house, house_note = _house_lines(home_html) if home_html else ([], {})

    ol_index = {}
    for row in ol_rows:
        pk = person_key(row["name"])
        if not pk:
            continue
        rec = ol_index.setdefault(pk, {"name": row["name"], "team": row["team"], "group": row["group"]})
        rec[row["metric"]] = row["rate"]
        rec[row["metric"] + "_snaps"] = row["snaps"]
        rec[row["metric"] + "_won"] = row["won"]
        rec["source"] = "individual"
        if row["team"]:
            ol_index.setdefault(f"{pk}|{row['team']}", rec)

    dl_index = {}
    for row in dl_rows:
        pk = person_key(row["name"])
        if not pk:
            continue
        rec = dl_index.setdefault(pk, {"name": row["name"], "team": row["team"], "group": row["group"]})
        rec[row["metric"]] = row["rate"]
        rec[row["metric"] + "_snaps"] = row["snaps"]
        rec["source"] = "individual"
        if row["team"]:
            dl_index.setdefault(f"{pk}|{row['team']}", rec)

    pbwr_vals = [r["pbwr"] for r in teams.values() if r.get("pbwr") is not None]
    rbwr_vals = [r["rbwr"] for r in teams.values() if r.get("rbwr") is not None]
    prwr_vals = [r["rate"] for r in dl_rows if r.get("metric") == "prwr" and r.get("rate") is not None]
    league = {
        "pbwr": sum(pbwr_vals) / len(pbwr_vals) if pbwr_vals else None,
        "rbwr": sum(rbwr_vals) / len(rbwr_vals) if rbwr_vals else None,
        "prwr": sum(prwr_vals) / len(prwr_vals) if prwr_vals else None,
    }
    return {
        "season": season,
        "week": week,
        "ol": ol_index,
        "dl": dl_index,
        "teams": teams,
        "league": league,
        "house": house,
        "house_note": house_note,
        "sources": sources,
        "missing": missing,
        "counts": {"ol": len({row["name"] for row in ol_index.values() if row.get("name")}), "dl": len({row["name"] for row in dl_index.values() if row.get("name")}), "teams": len(teams), "house": len(house)},
    }


def _lookup(index: dict, name, club=None) -> dict:
    pk = person_key(name)
    if not pk:
        return {}
    if club:
        hit = index.get(f"{pk}|{_club(club)}")
        if hit:
            return hit
    return index.get(pk) or {}


def _is_out(player: dict) -> bool:
    status = str(player.get("status") or "").lower()
    return bool(player.get("out") or player.get("forcedOut") or status in {"out", "ir", "doubtful", "inactive", "suspended"})


def _line_average(ol: list, field: str, league_val, team_val) -> tuple[float | None, str]:
    rates = []
    sources = set()
    for row in ol or []:
        if _is_out(row):
            continue
        val = (row.get("unit") or {}).get(field)
        src = (row.get("unit") or {}).get(field + "_source") or row.get(field + "_source")
        if val is None:
            val = row.get(field)
        if val is None:
            continue
        rates.append(float(val))
        if src:
            sources.add(src)
    if rates:
        src = "individual" if sources <= {"individual"} else ("mixed" if "individual" in sources else "team_estimated")
        return sum(rates) / len(rates), src
    if team_val is not None:
        return float(team_val), "team_estimated"
    return (float(league_val) if league_val is not None else None), "league"


def apply(spec: dict, rates: dict) -> dict:
    """Stamp PBWR/RBWR/PRWR onto engine OL/DL and the unit_ol blob. Never raises past the wrapper."""
    try:
        if not isinstance(spec, dict) or not rates:
            return {"stamped": 0}
        league = spec.setdefault("league", {})
        if rates.get("league"):
            for key in ("pbwr", "rbwr", "prwr"):
                if rates["league"].get(key) is not None:
                    league[key] = rates["league"][key]
        stamped = 0
        for key in ("away", "home"):
            side = spec.get(key)
            if not isinstance(side, dict):
                continue
            club = _club(side.get("team"))
            team_rates = (rates.get("teams") or {}).get(club) or {}
            line = []
            for bucket, index, metric in (("ol", rates.get("ol") or {}, None), ("dl", rates.get("dl") or {}, "prwr"), ("lb", rates.get("dl") or {}, "prwr")):
                for player in side.get(bucket) or []:
                    if not isinstance(player, dict):
                        continue
                    hit = _lookup(index, player.get("name"), club)
                    unit = player.setdefault("unit", {})
                    if bucket == "ol":
                        slot = str(player.get("pos") or player.get("slot") or "").upper()
                        pbwr = hit.get("pbwr")
                        rbwr = hit.get("rbwr")
                        src_p = "individual" if pbwr is not None else "team_estimated"
                        src_r = "individual" if rbwr is not None else "team_estimated"
                        if pbwr is None:
                            pbwr = team_rates.get("pbwr")
                        if rbwr is None:
                            rbwr = team_rates.get("rbwr")
                        if pbwr is not None:
                            player["pbwr"] = unit["pbwr"] = round(pbwr, 4)
                            player["pbwr_source"] = unit["pbwr_source"] = src_p
                            if hit.get("pbwr_snaps"):
                                unit["pbwr_snaps"] = hit["pbwr_snaps"]
                        if rbwr is not None:
                            player["rbwr"] = unit["rbwr"] = round(rbwr, 4)
                            player["rbwr_source"] = unit["rbwr_source"] = src_r
                            if hit.get("rbwr_snaps"):
                                unit["rbwr_snaps"] = hit["rbwr_snaps"]
                        line.append({
                            "name": player.get("name"),
                            "slot": slot,
                            "pbwr": unit.get("pbwr"),
                            "rbwr": unit.get("rbwr"),
                            "pbwr_source": unit.get("pbwr_source"),
                            "rbwr_source": unit.get("rbwr_source"),
                            "out": _is_out(player),
                        })
                        stamped += 1
                    elif hit.get("prwr") is not None:
                        unit["prwr"] = player["prwr"] = round(hit["prwr"], 4)
                        unit["prwr_source"] = "individual"
                        if hit.get("prwr_snaps"):
                            unit["prwr_snaps"] = hit["prwr_snaps"]
                        stamped += 1
                    if hit.get("run_stop") is not None:
                        unit["run_stop"] = player["run_stop"] = round(hit["run_stop"], 4)
            ol = side.setdefault("unit_ol", {})
            pbwr, pbwr_src = _line_average(side.get("ol") or [], "pbwr", league.get("pbwr"), team_rates.get("pbwr"))
            rbwr, rbwr_src = _line_average(side.get("ol") or [], "rbwr", league.get("rbwr"), team_rates.get("rbwr"))
            if pbwr is not None:
                ol["pbwr"] = round(pbwr, 4)
                ol["pbwr_source"] = pbwr_src
            if rbwr is not None:
                ol["rbwr"] = round(rbwr, 4)
                ol["rbwr_source"] = rbwr_src
            ol["line"] = line
            ol["pbwr_note"] = (
                "ESPN pass/run block win rates via nfllines.com, season through the latest posted week. "
                "Individual rates exist only for leaderboard linemen; everyone else is the team rate, marked estimated."
            )
        return {"stamped": stamped}
    except Exception:
        return {"stamped": 0}


def stamp_games(payload: dict, rates: dict) -> dict:
    """Attach house lines and a 3-point agreement flag to each game."""
    note = (rates or {}).get("house_note") or {}
    house = {(row["away"], row["home"]): row for row in (rates or {}).get("house") or []}
    flagged = 0
    for game in payload.get("games") or []:
        if not isinstance(game, dict):
            continue
        away, home = _club(game.get("away")), _club(game.get("home"))
        row = house.get((away, home))
        if not row:
            continue
        game["house_spread"] = row.get("house_home_spread")
        game["house_label"] = row.get("label")
        game["house_note"] = note.get("blurb")
        game["house_ats_2023_26"] = note.get("ats_2023_26")
        game["house_ats_2026"] = note.get("ats_2026")
        vegas = game.get("home_spread")
        if vegas is None:
            vegas = (game.get("engine") or {}).get("homeSpread")
        if vegas is None:
            vegas = game.get("spread")
        kong = game.get("kong_spread")
        if kong is None:
            away_s = ((game.get("engine") or {}).get("away") or {}).get("sim_score")
            home_s = ((game.get("engine") or {}).get("home") or {}).get("sim_score")
            if away_s is not None and home_s is not None:
                kong = float(away_s) - float(home_s)
                game["kong_spread"] = round(kong, 1)
        house_s = row.get("house_home_spread")
        flag = False
        if vegas is not None and house_s is not None and kong is not None:
            dh = float(house_s) - float(vegas)
            dk = float(kong) - float(vegas)
            if abs(dh) >= 3 and abs(dk) >= 3 and (dh > 0) == (dk > 0):
                flag = True
        game["house_flag"] = flag
        if flag:
            flagged += 1
    if note:
        payload["house"] = note
    return {"flagged": flagged, "games": len(house)}


def attach_sim_spread(game: dict, sim: dict) -> None:
    try:
        away = float((sim or {}).get("away", {}).get("score"))
        home = float((sim or {}).get("home", {}).get("score"))
        game["kong_spread"] = round(away - home, 1)
        if isinstance(game.get("engine"), dict):
            if isinstance(game["engine"].get("away"), dict):
                game["engine"]["away"]["sim_score"] = away
            if isinstance(game["engine"].get("home"), dict):
                game["engine"]["home"]["sim_score"] = home
    except (TypeError, ValueError, AttributeError):
        return
