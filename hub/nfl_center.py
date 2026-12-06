"""Free NFL data center. nflverse files only, plus rows the hub already stored.

Play-by-play is rolled into team-weeks and player-weeks. A missing file is
recorded and skipped. No paid feed is called. Altitude is not filled in.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date

import pandas as pd

from hub.history import NFL_SOURCE, _parquet
from hub.http_client import SourceFetchError
from hub.line_grades import _canon
from hub.nfl_availability import blocked_status
from hub.util import name_key, utcnow

SEASONS = (2023, 2024, 2025, 2026)
SCHEDULE_URL = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.parquet"
PBP_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{year}.parquet"
WEEK_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.parquet"
INJURY_URL = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{year}.parquet"
SNAP_URL = "https://github.com/nflverse/nflverse-data/releases/download/snap_counts/snap_counts_{year}.parquet"
ROSTER_URL = "https://github.com/nflverse/nflverse-data/releases/download/rosters/roster_{year}.parquet"
DEPTH_URL = "https://github.com/nflverse/nflverse-data/releases/download/depth_charts/depth_charts_{year}.parquet"
PARTICIPATION_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp_participation/pbp_participation_{year}.parquet"

PBP_COLUMNS = (
    "season", "week", "season_type", "posteam", "defteam", "play_type", "epa", "success",
    "pass", "rush", "down", "ydstogo", "yardline_100", "touchdown", "fixed_drive",
    "cpoe", "game_id", "receiver_player_name", "rusher_player_name",
)


def refresh(conn, data_dir, *, seasons: tuple[int, ...] = SEASONS) -> dict:
    """Download the free files and replace the center tables for those seasons."""
    fetched_at = utcnow()
    missing: list[str] = []
    schedule = _schedule(data_dir, missing)
    context = [row for row in _game_context(schedule, conn) if row.get("season") in set(seasons)]
    conn.execute("DELETE FROM nfl_game_context WHERE source=?", (NFL_SOURCE,))
    _replace(conn, "nfl_game_context", context, fetched_at, seasons)
    referees = _referees(schedule)
    _replace_referees(conn, referees, fetched_at)
    team_rows: list[dict] = []
    player_rows: list[dict] = []
    available: list[dict] = []
    conn.execute("DELETE FROM depth_charts WHERE source=?", (NFL_SOURCE,))
    for year in seasons:
        pbp = _try_frame(data_dir, PBP_URL.format(year=year), missing, columns=PBP_COLUMNS)
        if pbp is not None and not pbp.empty:
            team_rows.extend(_teams_from_pbp(pbp))
            player_rows.extend(_redzone_from_pbp(pbp))
        week = _try_frame(data_dir, WEEK_URL.format(year=year), missing)
        if week is not None and not week.empty:
            player_rows.extend(_players_from_week(week))
            if pbp is None or pbp.empty:
                team_rows.extend(_teams_from_week(week))
        snaps = _try_frame(data_dir, SNAP_URL.format(year=year), missing)
        if snaps is not None and not snaps.empty:
            player_rows.extend(_snaps(snaps))
        injuries = _try_frame(data_dir, INJURY_URL.format(year=year), missing)
        if injuries is not None and not injuries.empty:
            available.extend(_injuries(injuries))
        roster = _try_frame(data_dir, ROSTER_URL.format(year=year), missing)
        if roster is not None and not roster.empty:
            available.extend(_roster_status(roster))
        depth = _try_frame(data_dir, DEPTH_URL.format(year=year), missing)
        if depth is not None and not depth.empty:
            _store_depth(conn, depth, fetched_at)
    _note_participation(data_dir, missing, seasons)
    _replace_teams(conn, team_rows, fetched_at, seasons)
    _ensure_column(conn, "nfl_player_weeks", "sacks")
    _replace_players(conn, _merge_players(player_rows), fetched_at, seasons)
    _replace_availability(conn, available, fetched_at, seasons)
    conn.commit()
    fill_passing(conn, data_dir)
    from hub.nfl_tracking import refresh as refresh_tracking
    tracking = refresh_tracking(conn, data_dir, seasons=seasons)
    try:
        from hub.nfl_sim import current_week
        from hub.sources.sportsbooks import refresh as refresh_books
        books = refresh_books(conn, data_dir, season=2026, week=current_week(conn, 2026))
    except Exception as exc:
        books = {"error": type(exc).__name__ + ": " + str(exc)}
    return {
        "fetched_at": fetched_at,
        "seasons": list(seasons),
        "games": len(context),
        "team_weeks": len(team_rows),
        "player_weeks": len(player_rows),
        "availability": len(available),
        "referees": len(referees),
        "missing": missing,
        "tracking": tracking,
        "sportsbooks": books,
    }


def fill_passing(conn, data_dir) -> int:
    """Copy passing touchdowns and interceptions from the week file. Missing stays null."""
    if conn.execute("SELECT 1 FROM pragma_table_info('nfl_player_weeks') WHERE name='pass_tds'").fetchone() is None:
        return 0
    _ensure_column(conn, "nfl_player_weeks", "sacks")
    updated = 0
    for year in SEASONS:
        frame = _try_frame(data_dir, WEEK_URL.format(year=year), [])
        if frame is None or frame.empty or "passing_tds" not in frame.columns:
            continue
        name_col = "player_display_name" if "player_display_name" in frame.columns else "player_name"
        team_col = "recent_team" if "recent_team" in frame.columns else "team"
        payload = []
        for record in frame.itertuples(index=False):
            name = getattr(record, name_col, None)
            team = _canon(str(getattr(record, team_col, "") or ""))
            if not name or not team:
                continue
            payload.append((
                _float(getattr(record, "passing_tds", None)),
                _first_float(record, "passing_interceptions", "interceptions"),
                _first_float(record, "sacks_suffered", "sacks"),
                int(record.season), int(record.week), team, str(name),
            ))
        conn.executemany(
            """
            UPDATE nfl_player_weeks
               SET pass_tds=?, interceptions=?, sacks=?
             WHERE season=? AND week=? AND team=? AND player_name=? AND source='nflverse'
            """,
            payload,
        )
        updated += len(payload)
    conn.commit()
    return updated


def coverage(conn) -> dict:
    """Row counts for the data-center page. Missing tables return zeros."""
    found = {}
    for name in (
        "nfl_team_weeks", "nfl_player_weeks", "nfl_availability", "nfl_game_context",
        "nfl_referee", "nfl_slate_rows", "nfl_backtest",
    ):
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is None:
            found[name] = 0
            continue
        found[name] = int(conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
    return found


def _try_frame(data_dir, url: str, missing: list[str], columns: tuple[str, ...] | None = None):
    try:
        frame = _parquet(data_dir, url, NFL_SOURCE)
    except SourceFetchError as exc:
        missing.append(f"{url} ({exc})")
        return None
    if columns:
        keep = [name for name in columns if name in frame.columns]
        frame = frame[keep]
    return frame


def _schedule(data_dir, missing: list[str]) -> pd.DataFrame:
    frame = _try_frame(data_dir, SCHEDULE_URL, missing)
    if frame is None:
        return pd.DataFrame()
    if "game_type" in frame.columns:
        frame = frame[frame["game_type"].isin(["REG", "reg"])]
    return frame


def _game_context(schedule: pd.DataFrame, conn) -> list[dict]:
    if schedule.empty:
        return []
    coords = _coords(conn)
    previous: dict[str, tuple] = {}
    rows = []
    ordered = schedule.sort_values(["gameday", "gametime"] if "gametime" in schedule.columns else ["gameday"])
    for record in ordered.to_dict(orient="records"):
        away = _canon(str(record.get("away_team") or ""))
        home = _canon(str(record.get("home_team") or ""))
        if not away or not home:
            continue
        gameday = str(record.get("gameday") or "")[:10]
        away_prev = previous.get(away)
        home_prev = previous.get(home)
        away_rest = _days(away_prev[0], gameday) if away_prev else None
        home_rest = _days(home_prev[0], gameday) if home_prev else None
        away_miles = _miles(coords.get(away_prev[1]) if away_prev else None, coords.get(home))
        home_miles = _miles(coords.get(home_prev[1]) if home_prev else None, coords.get(home))
        rows.append({
            "game_key": str(record.get("game_id") or f"{gameday}-{away}-{home}"),
            "season": _int(record.get("season")),
            "week": _int(record.get("week")),
            "gameday": gameday,
            "away_team": away,
            "home_team": home,
            "surface": _text(record.get("surface")),
            "roof": _text(record.get("roof")),
            "stadium": _text(record.get("stadium")),
            "temp_f": _float(record.get("temp")),
            "wind_mph": _float(record.get("wind")),
            "referee": _text(record.get("referee")),
            "spread_line": _float(record.get("spread_line")),
            "total_line": _float(record.get("total_line")),
            "away_score": _int(record.get("away_score")),
            "home_score": _int(record.get("home_score")),
            "away_rest": away_rest,
            "home_rest": home_rest,
            "away_travel_miles": away_miles,
            "home_travel_miles": home_miles,
            "away_coach": _text(record.get("away_coach")),
            "home_coach": _text(record.get("home_coach")),
        })
        previous[away] = (gameday, home)
        previous[home] = (gameday, home)
    return rows


def _teams_from_pbp(frame: pd.DataFrame) -> list[dict]:
    if "season_type" in frame.columns:
        frame = frame[frame["season_type"].isin(["REG", "reg"])]
    plays = frame[frame["play_type"].isin(["pass", "run"])] if "play_type" in frame.columns else frame
    plays = plays[plays["posteam"].notna()] if "posteam" in plays.columns else plays
    rows = []
    if plays.empty or "posteam" not in plays.columns:
        return rows
    plays = plays.copy()
    plays["team"] = plays["posteam"].map(lambda team: _canon(str(team)))
    if "defteam" in plays.columns:
        plays["defense"] = plays["defteam"].map(lambda team: _canon(str(team)))
    plays["is_pass"] = plays["pass"].fillna(0).astype(float) if "pass" in plays.columns else 0.0
    plays["expected_pass"] = _expected_pass(plays) if "down" in plays.columns else plays["is_pass"]
    grouped = plays.groupby(["season", "week", "team"], dropna=False)
    defense = {}
    if "defense" in plays.columns and "epa" in plays.columns:
        for (season, week, team), block in plays.groupby(["season", "week", "defense"], dropna=False):
            defense[(int(season), int(week), team)] = float(block["epa"].mean()) if block["epa"].notna().any() else None
    for (season, week, team), block in grouped:
        if not team or pd.isna(season) or pd.isna(week):
            continue
        rz = block[block["yardline_100"] <= 20] if "yardline_100" in block.columns else block.iloc[0:0]
        drives = int(block["fixed_drive"].nunique()) if "fixed_drive" in block.columns else None
        games = int(block["game_id"].nunique()) if "game_id" in block.columns else None
        plays_n = int(len(block))
        rows.append({
            "season": int(season),
            "week": int(week),
            "team": team,
            "games": games,
            "plays": plays_n,
            "off_epa": _mean(block.get("epa")),
            "def_epa": defense.get((int(season), int(week), team)),
            "success_rate": _mean(block.get("success")),
            "pass_rate": _mean(block.get("is_pass")),
            "proe": _mean(block["is_pass"] - block["expected_pass"]) if "expected_pass" in block else None,
            "cpoe": _mean(block.get("cpoe")),
            "pace_plays": None if not games else plays_n / games,
            "plays_per_drive": None if not drives else plays_n / drives,
            "rz_plays": int(len(rz)),
            "rz_td_rate": None if rz.empty or "touchdown" not in rz.columns else _mean(rz["touchdown"]),
        })
    return rows


def _teams_from_week(frame: pd.DataFrame) -> list[dict]:
    """Fallback when play-by-play is missing. PROE and red-zone rate stay null."""
    if "season_type" in frame.columns:
        frame = frame[frame["season_type"].isin(["REG", "reg"])]
    frame = frame.copy()
    frame["team"] = frame["recent_team"].map(lambda team: _canon(str(team))) if "recent_team" in frame.columns else frame["team"].map(lambda team: _canon(str(team)))
    rows = []
    for (season, week, team), block in frame.groupby(["season", "week", "team"], dropna=False):
        if not team or pd.isna(season):
            continue
        attempts = float(block["attempts"].fillna(0).sum()) if "attempts" in block.columns else 0.0
        carries = float(block["carries"].fillna(0).sum()) if "carries" in block.columns else 0.0
        plays = attempts + carries
        games = int(block["game_id"].nunique()) if "game_id" in block.columns else None
        epa = 0.0
        epa_n = 0.0
        for column in ("passing_epa", "rushing_epa"):
            if column in block.columns:
                epa += float(block[column].fillna(0).sum())
                epa_n += float(block[column].notna().sum())
        rows.append({
            "season": int(season),
            "week": int(week),
            "team": team,
            "games": games,
            "plays": int(plays),
            "off_epa": None if plays <= 0 else epa / plays,
            "def_epa": None,
            "success_rate": None,
            "pass_rate": None if plays <= 0 else attempts / plays,
            "proe": None,
            "cpoe": _mean(block["passing_cpoe"]) if "passing_cpoe" in block.columns else None,
            "pace_plays": None if not games else plays / games,
            "plays_per_drive": None,
            "rz_plays": None,
            "rz_td_rate": None,
        })
    return rows


def _players_from_week(frame: pd.DataFrame) -> list[dict]:
    if "season_type" in frame.columns:
        frame = frame[frame["season_type"].isin(["REG", "reg"])]
    frame = frame[frame["position"].isin(["QB", "RB", "WR", "TE", "FB"])] if "position" in frame.columns else frame
    name_col = "player_display_name" if "player_display_name" in frame.columns else "player_name"
    team_col = "recent_team" if "recent_team" in frame.columns else "team"
    rows = []
    for record in frame.to_dict(orient="records"):
        name = _text(record.get(name_col))
        team = _canon(str(record.get(team_col) or ""))
        if not name or not team or pd.isna(record.get("week")):
            continue
        rows.append({
            "season": int(record["season"]),
            "week": int(record["week"]),
            "team": team,
            "player_name": name,
            "position": _text(record.get("position")),
            "games": 1,
            "targets": _float(record.get("targets")),
            "target_share": _float(record.get("target_share")),
            "air_yards": _float(record.get("receiving_air_yards")),
            "air_yard_share": _float(record.get("air_yards_share")),
            "carries": _float(record.get("carries")),
            "carry_share": None,
            "receptions": _float(record.get("receptions")),
            "rec_yards": _float(record.get("receiving_yards")),
            "rush_yards": _float(record.get("rushing_yards")),
            "pass_yards": _float(record.get("passing_yards")),
            "pass_attempts": _float(record.get("attempts")),
            "completions": _float(record.get("completions")),
            "pass_tds": _float(record.get("passing_tds")),
            "interceptions": _first_float(record, "passing_interceptions", "interceptions"),
            "sacks": _first_float(record, "sacks_suffered", "sacks"),
            "rec_tds": _float(record.get("receiving_tds")),
            "rush_tds": _float(record.get("rushing_tds")),
            "rz_targets": None,
            "rz_carries": None,
            "snaps": None,
            "snap_share": None,
            "cpoe": _float(record.get("passing_cpoe")),
        })
    return rows


def _redzone_from_pbp(frame: pd.DataFrame) -> list[dict]:
    if "yardline_100" not in frame.columns:
        return []
    if "season_type" in frame.columns:
        frame = frame[frame["season_type"].isin(["REG", "reg"])]
    zone = frame[frame["yardline_100"] <= 20]
    rows = []
    if "receiver_player_name" in zone.columns:
        passes = zone[zone["play_type"] == "pass"] if "play_type" in zone.columns else zone
        for (season, week, name), block in passes.groupby(["season", "week", "receiver_player_name"], dropna=False):
            if not isinstance(name, str) or not name.strip():
                continue
            team = _canon(str(block["posteam"].dropna().iloc[-1])) if block["posteam"].notna().any() else ""
            rows.append({
                "season": int(season), "week": int(week), "team": team, "player_name": name.strip(),
                "position": None, "games": 1, "rz_targets": float(len(block)), "rz_carries": None,
            })
    if "rusher_player_name" in zone.columns:
        rushes = zone[zone["play_type"] == "run"] if "play_type" in zone.columns else zone
        for (season, week, name), block in rushes.groupby(["season", "week", "rusher_player_name"], dropna=False):
            if not isinstance(name, str) or not name.strip():
                continue
            team = _canon(str(block["posteam"].dropna().iloc[-1])) if block["posteam"].notna().any() else ""
            rows.append({
                "season": int(season), "week": int(week), "team": team, "player_name": name.strip(),
                "position": None, "games": 1, "rz_targets": None, "rz_carries": float(len(block)),
            })
    return rows


def _snaps(frame: pd.DataFrame) -> list[dict]:
    if "player" not in frame.columns and "player_name" not in frame.columns:
        return []
    name_col = "player" if "player" in frame.columns else "player_name"
    rows = []
    for record in frame.to_dict(orient="records"):
        name = _text(record.get(name_col))
        if not name or pd.isna(record.get("week")):
            continue
        offense = _float(record.get("offense_pct"))
        if offense is not None and offense > 1.5:
            offense = offense / 100.0
        rows.append({
            "season": int(record["season"]),
            "week": int(record["week"]),
            "team": _canon(str(record.get("team") or "")),
            "player_name": name,
            "position": _text(record.get("position")),
            "games": 1,
            "snaps": _float(record.get("offense_snaps")),
            "snap_share": offense,
        })
    return rows


def _injuries(frame: pd.DataFrame) -> list[dict]:
    rows = []
    name_col = "full_name" if "full_name" in frame.columns else "player_name" if "player_name" in frame.columns else None
    if name_col is None:
        return rows
    status_col = "report_status" if "report_status" in frame.columns else "status" if "status" in frame.columns else None
    if status_col is None:
        return rows
    for record in frame.to_dict(orient="records"):
        name = _text(record.get(name_col))
        status = _text(record.get(status_col))
        if not name or not status:
            continue
        report_date = _text(record.get("date_modified") or record.get("report_date"))
        rows.append({
            "season": _int(record.get("season")),
            "week": _int(record.get("week")),
            "team": _canon(str(record.get("team") or "")),
            "player_name": name,
            "status": status,
            "report_date": None if report_date is None else report_date[:10],
        })
    return rows


def _roster_status(frame: pd.DataFrame) -> list[dict]:
    rows = []
    name_col = "player_name" if "player_name" in frame.columns else "full_name" if "full_name" in frame.columns else None
    if name_col is None or "status" not in frame.columns:
        return rows
    week_col = "week" if "week" in frame.columns else None
    for record in frame.to_dict(orient="records"):
        status = _text(record.get("status"))
        name = _text(record.get(name_col))
        if not name or not status or not blocked_status(status):
            continue
        rows.append({
            "season": _int(record.get("season")),
            "week": _int(record.get(week_col)) if week_col else None,
            "team": _canon(str(record.get("team") or "")),
            "player_name": name,
            "status": status,
            "report_date": None,
        })
    return rows


def _referees(schedule: pd.DataFrame) -> list[dict]:
    if schedule.empty or "referee" not in schedule.columns:
        return []
    bucket: dict[str, list] = defaultdict(list)
    for record in schedule.to_dict(orient="records"):
        name = _text(record.get("referee"))
        if not name or record.get("home_score") is None or record.get("away_score") is None:
            continue
        if pd.isna(record.get("home_score")):
            continue
        margin = float(record["home_score"]) - float(record["away_score"])
        spread = _float(record.get("spread_line"))
        total = _float(record.get("total_line"))
        points = float(record["home_score"]) + float(record["away_score"])
        cover = None if spread is None else margin - spread > 0
        # A positive nflverse spread_line means the home team is favored.
        # Home covers when the home margin beats that number.
        over = None if total is None else points > total
        bucket[name].append((cover, over))
    rows = []
    for name, pairs in bucket.items():
        covers = [item[0] for item in pairs if item[0] is not None]
        overs = [item[1] for item in pairs if item[1] is not None]
        if len(covers) < 20 and len(overs) < 20:
            continue
        rows.append({
            "referee": name,
            "games": len(pairs),
            "home_cover_rate": None if len(covers) < 20 else sum(covers) / len(covers),
            "over_rate": None if len(overs) < 20 else sum(overs) / len(overs),
        })
    return rows


def _expected_pass(frame: pd.DataFrame) -> pd.Series:
    """Down-and-distance baseline. Not nflfastR xpass."""
    down = frame["down"].fillna(1)
    togo = frame["ydstogo"].fillna(10) if "ydstogo" in frame.columns else 10
    early = down <= 2
    short = togo <= 3
    medium = (togo > 3) & (togo <= 7)
    expected = pd.Series(0.58, index=frame.index)
    expected = expected.mask(early & short, 0.40)
    expected = expected.mask(early & medium, 0.52)
    expected = expected.mask(early & (togo > 7), 0.58)
    expected = expected.mask(~early & short, 0.35)
    expected = expected.mask(~early & medium, 0.62)
    expected = expected.mask(~early & (togo > 7), 0.78)
    return expected


def _merge_players(rows: list[dict]) -> list[dict]:
    merged: dict[tuple, dict] = {}
    for row in rows:
        if not row.get("player_name") or not row.get("team"):
            continue
        key = (row["season"], row["week"], row["team"], name_key(row["player_name"]))
        current = merged.get(key)
        if current is None:
            merged[key] = dict(row)
            continue
        for field, value in row.items():
            if value is not None and current.get(field) is None:
                current[field] = value
    return list(merged.values())


def _replace(conn, table: str, rows: list[dict], fetched_at: str, seasons: tuple[int, ...]) -> None:
    if not rows:
        return
    marks = ",".join("?" for _ in seasons)
    conn.execute(f"DELETE FROM {table} WHERE season IN ({marks}) AND source=?", (*seasons, NFL_SOURCE))
    columns = [name for name in rows[0].keys()]
    sql = f"INSERT INTO {table} ({', '.join(columns)}, source, fetched_at) VALUES ({', '.join('?' for _ in columns)}, ?, ?)"
    conn.executemany(sql, [tuple(row[name] for name in columns) + (NFL_SOURCE, fetched_at) for row in rows])


def _replace_teams(conn, rows: list[dict], fetched_at: str, seasons: tuple[int, ...]) -> None:
    _replace(conn, "nfl_team_weeks", rows, fetched_at, seasons)


def _replace_players(conn, rows: list[dict], fetched_at: str, seasons: tuple[int, ...]) -> None:
    if not rows:
        return
    blank = {
        "position": None, "games": None, "targets": None, "target_share": None, "air_yards": None,
        "air_yard_share": None, "carries": None, "carry_share": None, "receptions": None,
        "rec_yards": None, "rush_yards": None, "pass_yards": None, "pass_attempts": None,
        "completions": None, "pass_tds": None, "interceptions": None, "sacks": None, "rec_tds": None, "rush_tds": None, "rz_targets": None,
        "rz_carries": None, "snaps": None, "snap_share": None, "cpoe": None,
    }
    filled = []
    for row in rows:
        item = dict(blank)
        item.update(row)
        filled.append(item)
    _replace(conn, "nfl_player_weeks", filled, fetched_at, seasons)


def _replace_availability(conn, rows: list[dict], fetched_at: str, seasons: tuple[int, ...]) -> None:
    if not rows:
        return
    marks = ",".join("?" for _ in seasons)
    conn.execute(
        f"DELETE FROM nfl_availability WHERE season IN ({marks}) AND source=?",
        (*seasons, NFL_SOURCE),
    )
    unique = {}
    for row in rows:
        key = (row.get("season"), row.get("week"), row.get("team") or "", row["player_name"], row["status"])
        unique[key] = row
    rows = list(unique.values())
    conn.executemany(
        """
        INSERT INTO nfl_availability (season, week, team, player_name, status, report_date, source, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (row.get("season"), row.get("week"), row.get("team"), row["player_name"], row["status"], row.get("report_date"), NFL_SOURCE, fetched_at)
            for row in rows
        ],
    )


def _replace_referees(conn, rows: list[dict], fetched_at: str) -> None:
    conn.execute("DELETE FROM nfl_referee WHERE source=?", (NFL_SOURCE,))
    if not rows:
        return
    conn.executemany(
        """
        INSERT INTO nfl_referee (referee, games, home_cover_rate, over_rate, source, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [(row["referee"], row["games"], row["home_cover_rate"], row["over_rate"], NFL_SOURCE, fetched_at) for row in rows],
    )


def _coords(conn) -> dict[str, tuple[float, float]]:
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='stadiums'").fetchone() is None:
        return {}
    found = {}
    for row in conn.execute("SELECT team, latitude, longitude FROM stadiums WHERE sport='nfl'"):
        if row["latitude"] is None:
            continue
        found[_canon(row["team"])] = (float(row["latitude"]), float(row["longitude"]))
    return found


def _days(earlier: str | None, later: str) -> int | None:
    if not earlier or not later or len(earlier) < 10 or len(later) < 10:
        return None
    try:
        return (date.fromisoformat(later[:10]) - date.fromisoformat(earlier[:10])).days
    except ValueError:
        return None


def _miles(origin: tuple[float, float] | None, dest: tuple[float, float] | None) -> float | None:
    if origin is None or dest is None:
        return None
    lat1, lon1 = math.radians(origin[0]), math.radians(origin[1])
    lat2, lon2 = math.radians(dest[0]), math.radians(dest[1])
    arc = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * math.asin(min(1.0, math.sqrt(arc)))


def _store_depth(conn, frame: pd.DataFrame, fetched_at: str) -> None:
    """Skill-position chart. Weekly files and the newer dated snapshot both fit."""
    if "pos_abb" in frame.columns and "dt" in frame.columns:
        stamp = str(frame["dt"].max())
        frame = frame[frame["dt"] == frame["dt"].max()]
        skill = {"QB", "RB", "FB", "HB", "WR", "TE", "LWR", "RWR", "SWR", "SLWR"}
        payload = []
        for record in frame.to_dict(orient="records"):
            position = _text(record.get("pos_abb"))
            name = _text(record.get("player_name"))
            team = _canon(str(record.get("team") or ""))
            if not name or not team or position not in skill:
                continue
            payload.append((
                "nfl", team, name, position, _text(record.get("pos_grp")),
                _int(record.get("pos_rank")), stamp[:10], NFL_SOURCE, fetched_at,
            ))
        conn.executemany(
            """
            INSERT OR IGNORE INTO depth_charts (
              sport, team, player_name, position, pos_group, pos_rank, as_of, source, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            payload,
        )
        return
    name_col = "full_name" if "full_name" in frame.columns else "player_name" if "player_name" in frame.columns else None
    if name_col is None:
        return
    team_col = "club_code" if "club_code" in frame.columns else "team" if "team" in frame.columns else None
    if team_col is None:
        return
    pos_col = "position" if "position" in frame.columns else "depth_position" if "depth_position" in frame.columns else None
    kept = {"QB", "RB", "WR", "TE", "FB"}
    payload = []
    for record in frame.to_dict(orient="records"):
        name = _text(record.get(name_col))
        team = _canon(str(record.get(team_col) or ""))
        position = _text(record.get(pos_col)) if pos_col else None
        if not name or not team or (position and position not in kept):
            continue
        season = _int(record.get("season"))
        week = _int(record.get("week"))
        as_of = f"{season}-W{week or 0:02d}"
        payload.append((
            "nfl", team, name, position, _text(record.get("formation")),
            _int(record.get("depth_team")), as_of, NFL_SOURCE, fetched_at,
        ))
    conn.executemany(
        """
        INSERT OR IGNORE INTO depth_charts (
          sport, team, player_name, position, pos_group, pos_rank, as_of, source, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        payload,
    )


def _note_participation(data_dir, missing: list[str], seasons: tuple[int, ...]) -> None:
    """Route participation is not in the week file. Try one season and record the result."""
    year = seasons[-1]
    url = PARTICIPATION_URL.format(year=year)
    frame = _try_frame(data_dir, url, missing)
    if frame is None:
        missing.append("route participation is not stored; the participation file did not download")
        return
    route_cols = [name for name in frame.columns if "route" in name.lower()]
    if not route_cols:
        missing.append(f"{url} downloaded with no route column, so route share was not stored")


def _mean(values) -> float | None:
    if values is None:
        return None
    series = values.dropna() if hasattr(values, "dropna") else pd.Series(values).dropna()
    if series.empty:
        return None
    return float(series.mean())



def _first_float(record, *keys):
    """First numeric value among names. nflverse weekly now uses passing_interceptions and sacks_suffered."""
    for key in keys:
        if isinstance(record, dict):
            if key not in record:
                continue
            value = record[key]
        else:
            if not hasattr(record, key):
                continue
            value = getattr(record, key)
        number = _float(value)
        if number is not None:
            return number
    return None


def _ensure_column(conn, table: str, name: str, decl: str = "REAL") -> None:
    found = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if name not in found:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def _float(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value):
    number = _float(value)
    if number is None:
        return None
    return int(number)


def _text(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text or None
