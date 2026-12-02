"""Referee bias profiles, week assignments, and an out-of-sample backtest.

nflverse games and play-by-play, 2018-2026 regular season. Week
assignments come from Football Zebras for the current board week. If
the crews are not posted yet, every game on this week's slate shows
TBA instead of last week's officials. The sim is only touched when
the backtest clears the closing line.
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from hub.line_grades import _canon

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache" / "refs"
TZ = ZoneInfo("America/Chicago")
SEASONS = range(2018, 2027)
PRIOR_K = 40
MIN_PRIOR = 30
BREAKEVEN_110 = 110 / 210  # 0.5238, win rate needed at -110
SCHEDULE_URL = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.parquet"
PBP_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{year}.parquet"
WEEK_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.parquet"
ZEBRAS_URL = "https://www.footballzebras.com/{year}/{month:02d}/week-{week}-referee-assignments-{year}/"
PBP_COLS = (
    "game_id", "season", "week", "season_type", "home_team", "away_team",
    "play_type", "penalty", "penalty_team", "penalty_yards", "penalty_type",
)
WEEK_COLS = (
    "player_display_name", "player_name", "position", "position_group",
    "season", "week", "season_type", "game_id", "team",
    "passing_yards", "rushing_yards", "receiving_yards",
    "attempts", "carries", "targets",
)

# Football Zebras uses nicknames ("Chiefs at Rams Carl Cheffers").
NICK_TO_ABBR = {
    "Cardinals": "ARI", "Falcons": "ATL", "Ravens": "BAL", "Bills": "BUF",
    "Panthers": "CAR", "Bears": "CHI", "Bengals": "CIN", "Browns": "CLE",
    "Cowboys": "DAL", "Broncos": "DEN", "Lions": "DET", "Packers": "GB",
    "Texans": "HOU", "Colts": "IND", "Jaguars": "JAX", "Jags": "JAX",
    "Chiefs": "KC", "Raiders": "LV", "Chargers": "LAC", "Rams": "LAR",
    "Dolphins": "MIA", "Vikings": "MIN", "Patriots": "NE", "Saints": "NO",
    "Giants": "NYG", "Jets": "NYJ", "Eagles": "PHI", "Steelers": "PIT",
    "Seahawks": "SEA", "49ers": "SF", "Buccaneers": "TB", "Bucs": "TB",
    "Titans": "TEN", "Commanders": "WSH", "Washington": "WSH",
}

TYPE_BUCKETS = (
    ("dpi", ("defensive pass interference",)),
    ("opi", ("offensive pass interference",)),
    ("holding", ("offensive holding",)),
    ("def_holding", ("defensive holding",)),
    ("roughing", ("roughing the passer",)),
    ("unnecessary_roughness", ("unnecessary roughness",)),
    ("offside", ("defensive offside", "neutral zone infraction", "encroachment", "offside")),
    ("false_start", ("false start",)),
    ("illegal_contact", ("illegal contact",)),
    ("face_mask", ("face mask", "facemask")),
    ("illegal_formation", ("illegal formation", "illegal shift", "illegal motion", "illegal procedure")),
    ("delay", ("delay of game",)),
    ("illegal_block", ("illegal block", "illegal block above the waist", "chop block")),
    ("personal_foul", ("personal foul", "unsportsmanlike", "taunting", "disqualification")),
)


def publish(root: Path | None = None, *, force_full: bool = False, assignments_only: bool = False) -> dict:
    """Write pwa/data/referees.json and data/referees.json. Never raises to the job."""
    root = root or ROOT
    cache = root / "data" / "cache" / "refs"
    if assignments_only:
        document = _refresh_assignments_only(root)
    elif force_full or _cache_ready(cache):
        document = _build_full(root, cache)
    else:
        document = _refresh_assignments_only(root)
    return _write(root, document)


def refresh_assignments(root: Path | None = None) -> dict:
    """Reload this week's Football Zebras crews onto existing referee profiles."""
    return publish(root, assignments_only=True)


def slate_week(root: Path | None = None) -> int | None:
    slate = _slate(root or ROOT)
    week = slate.get("week")
    return int(week) if week else None


def slate_season(root: Path | None = None) -> int | None:
    slate = _slate(root or ROOT)
    season = slate.get("season")
    return int(season) if season else None


def stamp_engine(engine: dict | None, document: dict | None = None) -> None:
    """Attach ref context. Apply a capped plays/totals nudge only if the backtest survives."""
    if not isinstance(engine, dict):
        return
    document = document if isinstance(document, dict) else _load_document()
    if not document:
        return
    home = _canon(str(engine.get("home_team") or (engine.get("home") or {}).get("team") or ""))
    away = _canon(str(engine.get("away_team") or (engine.get("away") or {}).get("team") or ""))
    row = _assignment_for(document, away, home)
    if not row:
        return
    engine["ref"] = row
    if not document.get("feeds_sim"):
        return
    adj = row.get("sim_adj") or 0
    try:
        adj = max(-0.02, min(0.02, float(adj)))
    except (TypeError, ValueError):
        return
    if not adj:
        return
    engine["ref_plays_mult"] = 1.0 + adj
    engine["ref_total_mult"] = 1.0 + adj


def stamp_payload(payload: dict | None) -> None:
    if not isinstance(payload, dict):
        return
    document = _load_document()
    if not document:
        return
    for game in payload.get("games") or []:
        if not isinstance(game, dict):
            continue
        home = _canon(str(game.get("home_team") or game.get("home") or ""))
        away = _canon(str(game.get("away_team") or game.get("away") or ""))
        row = _assignment_for(document, away, home)
        if row:
            game["ref"] = row
        stamp_engine(game.get("engine"), document)


def attach_warroom(document: dict | None) -> None:
    """Add a refs block and per-prop ref context. Never fails the War Room."""
    if not isinstance(document, dict):
        return
    try:
        refs = _load_document()
        if not refs:
            return
        short = {
            "week": refs.get("week"),
            "season": refs.get("season"),
            "feeds_sim": bool(refs.get("feeds_sim")),
            "verdict": (refs.get("backtest") or {}).get("verdict") or "info_only",
            "note": refs.get("sim_note"),
            "generated_at_ct": refs.get("generated_at_ct"),
            "assignments": refs.get("assignments") or [],
        }
        document["refs"] = short
        index = {(row.get("away"), row.get("home")): row for row in short["assignments"]}
        for card in document.get("props") or []:
            packet = card.get("packet") if isinstance(card, dict) else None
            if not isinstance(packet, dict):
                continue
            away, home = _split_game(packet.get("game"))
            row = index.get((away, home))
            if row:
                packet["ref"] = {
                    "name": row.get("referee"),
                    "flags_pg": (row.get("ref") or {}).get("flags_pg"),
                    "over_rate": (row.get("ref") or {}).get("over_rate"),
                    "home_ats": (row.get("ref") or {}).get("home_ats"),
                    "confidence": (row.get("ref") or {}).get("confidence"),
                    "verdict": short["verdict"],
                    "feeds_sim": short["feeds_sim"],
                }
    except Exception as exc:
        print(f"warroom refs attach skipped: {type(exc).__name__}")


def _write(root: Path, document: dict) -> dict:
    payload = json.dumps(document, separators=(",", ":"), default=str)
    for dest in (root / "pwa" / "data", root / "data"):
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "referees.json").write_text(payload)
    backtest = document.get("backtest") or {}
    return {
        "generated_at": document.get("generated_at"),
        "refs": len(document.get("refs") or []),
        "assignments": len(document.get("assignments") or []),
        "feeds_sim": bool(document.get("feeds_sim")),
        "verdict": backtest.get("verdict"),
        "path": str(root / "pwa" / "data" / "referees.json"),
    }


def _build_full(root: Path, cache: Path) -> dict:
    cache.mkdir(parents=True, exist_ok=True)
    games = _load_games(cache)
    penalties = _load_penalties(cache)
    games = games.merge(penalties, on="game_id", how="left")
    for col in ("flags", "penalty_yards", "home_flags", "away_flags", "plays"):
        if col in games.columns:
            games[col] = games[col].fillna(0)
    games["flag_diff"] = games["home_flags"] - games["away_flags"]
    types = _load_types(cache, games)
    yards = _load_player_yards(cache, games)
    league = _league(games, yards)
    current = _current_refs(games)
    profiles = [_profile(name, games, types, yards, league) for name in current]
    backtest = _backtest(games, penalties)
    feeds = _feeds_sim(backtest)
    assignments, source, off = _assignments(root, {row["name"]: row for row in profiles}, feeds)
    slate = _slate(root)
    now = datetime.now(timezone.utc)
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_at_ct": now.astimezone(TZ).strftime("%Y-%m-%d %-I:%M %p CT"),
        "seasons": [2018, 2026],
        "source": "nflverse",
        "assignments_source": source,
        "week": slate.get("week"),
        "season": slate.get("season") or 2026,
        "feeds_sim": feeds,
        "sim_note": _sim_note(feeds, backtest),
        "league": league,
        "backtest": backtest,
        "refs": profiles,
        "assignments": assignments,
        "off": off,
    }


def _refresh_assignments_only(root: Path) -> dict:
    existing = _load_document(root) or {}
    if not existing.get("refs"):
        raise FileNotFoundError("referees.json is missing and nflverse cache is not on this machine")
    profiles = {row["name"]: row for row in existing["refs"]}
    feeds = bool(existing.get("feeds_sim"))
    assignments, source, off = _assignments(root, profiles, feeds)
    slate = _slate(root)
    now = datetime.now(timezone.utc)
    existing["generated_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    existing["generated_at_ct"] = now.astimezone(TZ).strftime("%Y-%m-%d %-I:%M %p CT")
    existing["assignments_source"] = source
    existing["assignments"] = assignments
    existing["off"] = off
    existing["week"] = slate.get("week") or existing.get("week")
    existing["season"] = slate.get("season") or existing.get("season") or 2026
    return existing


def _cache_ready(cache: Path) -> bool:
    if not (cache / "games.parquet").exists():
        return False
    return all((cache / f"play_by_play_{year}.parquet").exists() for year in SEASONS)


def _load_games(cache: Path) -> pd.DataFrame:
    path = cache / "games.parquet"
    if not path.exists():
        _download(SCHEDULE_URL, path)
    frame = pd.read_parquet(path)
    frame = frame[frame["game_type"] == "REG"].copy()
    frame = frame[frame["season"].between(2018, 2026)]
    frame = frame[frame["referee"].notna() & (frame["referee"].astype(str).str.strip() != "")]
    frame["home_team"] = frame["home_team"].map(lambda value: _canon(str(value)))
    frame["away_team"] = frame["away_team"].map(lambda value: _canon(str(value)))
    frame["referee"] = frame["referee"].astype(str).str.strip()
    frame["home_score"] = pd.to_numeric(frame["home_score"], errors="coerce")
    frame["away_score"] = pd.to_numeric(frame["away_score"], errors="coerce")
    frame["spread_line"] = pd.to_numeric(frame["spread_line"], errors="coerce")
    frame["total_line"] = pd.to_numeric(frame["total_line"], errors="coerce")
    done = frame["home_score"].notna() & frame["away_score"].notna()
    frame["points"] = frame["home_score"] + frame["away_score"]
    frame["margin"] = frame["home_score"] - frame["away_score"]
    frame["home_win"] = pd.NA
    frame.loc[done, "home_win"] = frame.loc[done, "margin"] > 0
    frame["home_ats"] = pd.NA
    ats = done & frame["spread_line"].notna()
    # Positive nflverse spread_line means the home team is favored.
    frame.loc[ats, "home_cover_margin"] = frame.loc[ats, "margin"] - frame.loc[ats, "spread_line"]
    frame.loc[ats, "home_ats"] = frame.loc[ats, "home_cover_margin"] > 0
    frame.loc[ats & (frame["home_cover_margin"] == 0), "home_ats"] = pd.NA
    frame["over"] = pd.NA
    over = done & frame["total_line"].notna()
    frame.loc[over, "total_diff"] = frame.loc[over, "points"] - frame.loc[over, "total_line"]
    frame.loc[over, "over"] = frame.loc[over, "total_diff"] > 0
    frame.loc[over & (frame["total_diff"] == 0), "over"] = pd.NA
    frame["completed"] = done
    return frame


def _load_penalties(cache: Path) -> pd.DataFrame:
    rows = []
    for year in SEASONS:
        frame = _pbp(cache, year)
        if frame is None or frame.empty:
            continue
        if "season_type" in frame.columns:
            frame = frame[frame["season_type"].astype(str).str.upper().isin({"REG", "REGULAR"})]
        accepted = frame["penalty"].fillna(0).astype(float).eq(1) & frame["penalty_yards"].fillna(0).astype(float).gt(0)
        plays = frame["play_type"].isin(("pass", "run"))
        home = frame["home_team"].map(lambda value: _canon(str(value)))
        away = frame["away_team"].map(lambda value: _canon(str(value)))
        pen_team = frame["penalty_team"].map(lambda value: _canon(str(value)) if pd.notna(value) else "")
        grouped = frame.assign(
            accepted=accepted,
            yards=frame["penalty_yards"].fillna(0).astype(float).where(accepted, 0),
            home_flag=accepted & (pen_team == home),
            away_flag=accepted & (pen_team == away),
            is_play=plays,
        ).groupby("game_id", dropna=True).agg(
            flags=("accepted", "sum"),
            penalty_yards=("yards", "sum"),
            home_flags=("home_flag", "sum"),
            away_flags=("away_flag", "sum"),
            plays=("is_play", "sum"),
        ).reset_index()
        rows.append(grouped)
    if not rows:
        return pd.DataFrame(columns=["game_id", "flags", "penalty_yards", "home_flags", "away_flags", "plays"])
    return pd.concat(rows, ignore_index=True)


def _load_types(cache: Path, games: pd.DataFrame) -> dict[str, dict[str, dict]]:
    ref_of = games.set_index("game_id")["referee"].to_dict()
    buckets: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    games_n: dict[str, int] = defaultdict(int)
    seen_games: dict[str, set] = defaultdict(set)
    for year in SEASONS:
        frame = _pbp(cache, year)
        if frame is None or frame.empty:
            continue
        accepted = frame["penalty"].fillna(0).astype(float).eq(1) & frame["penalty_yards"].fillna(0).astype(float).gt(0)
        for record in frame.loc[accepted, ["game_id", "penalty_type"]].itertuples(index=False):
            ref = ref_of.get(record.game_id)
            if not ref:
                continue
            bucket = _type_bucket(record.penalty_type)
            buckets[ref][bucket] += 1
            if record.game_id not in seen_games[ref]:
                seen_games[ref].add(record.game_id)
                games_n[ref] += 1
    out: dict[str, dict[str, dict]] = {}
    for ref, counts in buckets.items():
        n = max(games_n[ref], 1)
        items = []
        for name, count in sorted(counts.items(), key=lambda item: item[1], reverse=True):
            items.append({"type": name, "count": int(count), "per_game": round(count / n, 3)})
        out[ref] = {"games": n, "types": items}
    return out


def _load_player_yards(cache: Path, games: pd.DataFrame) -> pd.DataFrame:
    chunks = []
    for year in SEASONS:
        path = cache / f"stats_player_week_{year}.parquet"
        if not path.exists():
            try:
                _download(WEEK_URL.format(year=year), path)
            except Exception:
                continue
        frame = pd.read_parquet(path, columns=[name for name in WEEK_COLS if _has_col(path, name)])
        if "season_type" in frame.columns:
            frame = frame[frame["season_type"].astype(str).str.upper().isin({"REG", "REGULAR"})]
        chunks.append(frame)
    if not chunks:
        return pd.DataFrame()
    yards = pd.concat(chunks, ignore_index=True)
    ref = games[["game_id", "referee", "season", "week"]].drop_duplicates()
    yards = yards.merge(ref, on="game_id", how="inner")
    name_col = "player_display_name" if "player_display_name" in yards.columns else "player_name"
    yards["player"] = yards[name_col].astype(str)
    yards["team"] = yards["team"].map(lambda value: _canon(str(value)))
    yards["position"] = yards.get("position", pd.Series(dtype=str)).astype(str).str.upper()
    for col in ("passing_yards", "rushing_yards", "receiving_yards", "attempts", "carries", "targets"):
        if col in yards.columns:
            yards[col] = pd.to_numeric(yards[col], errors="coerce").fillna(0)
        else:
            yards[col] = 0
    return yards


def _league(games: pd.DataFrame, yards: pd.DataFrame) -> dict:
    done = games[games["completed"] == True]  # noqa: E712
    flags = done["flags"] if "flags" in done.columns else pd.Series(dtype=float)
    return {
        "games": int(len(done)),
        "home_win": _rate(done["home_win"]),
        "home_ats": _rate(done["home_ats"]),
        "over": _rate(done["over"]),
        "points": _mean(done["points"]),
        "total_vs_close": _mean(done["total_diff"]) if "total_diff" in done.columns else None,
        "flags_pg": _mean(flags),
        "penalty_yards_pg": _mean(done["penalty_yards"]) if "penalty_yards" in done.columns else None,
        "flag_diff": _mean(done["flag_diff"]) if "flag_diff" in done.columns else None,
        "plays_pg": _mean(done["plays"]) if "plays" in done.columns else None,
        "qb_pass_yds": _pos_mean(yards, "QB", "passing_yards", min_stat="attempts"),
        "rush_yds": _pos_mean(yards, ("RB", "FB"), "rushing_yards", min_stat="carries"),
        "wr_te_rec_yds": _pos_mean(yards, ("WR", "TE"), "receiving_yards", min_stat="targets"),
    }


def _current_refs(games: pd.DataFrame) -> list[str]:
    worked = set(games.loc[games["season"] == 2026, "referee"].dropna().unique())
    return sorted(name for name in worked if name)


def _profile(name: str, games: pd.DataFrame, types: dict, yards: pd.DataFrame, league: dict) -> dict:
    subset = games[(games["referee"] == name) & (games["completed"] == True)]  # noqa: E712
    n = int(len(subset))
    flags_pg = _mean(subset["flags"]) if n else None
    yards_pg = _mean(subset["penalty_yards"]) if n else None
    home_flags = _mean(subset["home_flags"]) if n else None
    away_flags = _mean(subset["away_flags"]) if n else None
    diff = _mean(subset["flag_diff"]) if n else None
    plays = _mean(subset["plays"]) if n else None
    home_win = _rate(subset["home_win"])
    home_ats = _rate(subset["home_ats"])
    over = _rate(subset["over"])
    points = _mean(subset["points"])
    total_vs = _mean(subset["total_diff"]) if "total_diff" in subset.columns else None
    player = _player_effects(name, yards, league, n)
    shrunk = {
        "over": _shrink(over, n, league["over"]),
        "home_ats": _shrink(home_ats, n, league["home_ats"]),
        "home_win": _shrink(home_win, n, league["home_win"]),
        "flags_pg": _shrink(flags_pg, n, league["flags_pg"]),
        "penalty_yards_pg": _shrink(yards_pg, n, league["penalty_yards_pg"]),
        "flag_diff": _shrink(diff, n, league["flag_diff"] or 0),
        "plays_pg": _shrink(plays, n, league["plays_pg"]),
        "points": _shrink(points, n, league["points"]),
        "total_vs_close": _shrink(total_vs, n, league["total_vs_close"] or 0),
    }
    bias = {
        "over_pp": _pp(shrunk["over"], league["over"]),
        "home_ats_pp": _pp(shrunk["home_ats"], league["home_ats"]),
        "home_win_pp": _pp(shrunk["home_win"], league["home_win"]),
        "flags_pct": _rel(shrunk["flags_pg"], league["flags_pg"]),
        "penalty_yards_pct": _rel(shrunk["penalty_yards_pg"], league["penalty_yards_pg"]),
        "home_flag_diff": _r(shrunk["flag_diff"], 3),
        "plays_pct": _rel(shrunk["plays_pg"], league["plays_pg"]),
        "points_pct": _rel(shrunk["points"], league["points"]),
        "total_vs_close": _r(shrunk["total_vs_close"], 2),
        "pass_yds_pct": player.get("qb_pass_bias_pct"),
        "rush_yds_pct": player.get("rush_bias_pct"),
        "rec_yds_pct": player.get("rec_bias_pct"),
    }
    return {
        "name": name,
        "games": n,
        "seasons": _season_span(subset),
        "confidence": _confidence(n),
        "flags_pg": _r(flags_pg, 2),
        "penalty_yards_pg": _r(yards_pg, 1),
        "home_flags_pg": _r(home_flags, 2),
        "away_flags_pg": _r(away_flags, 2),
        "flag_diff": _r(diff, 2),
        "plays_pg": _r(plays, 1),
        "home_win": _r(home_win, 3),
        "home_ats": _r(home_ats, 3),
        "over": _r(over, 3),
        "points": _r(points, 1),
        "total_vs_close": _r(total_vs, 2),
        "types": (types.get(name) or {}).get("types") or [],
        "shrunk": {key: _r(value, 4 if key in {"over", "home_ats", "home_win"} else 3) for key, value in shrunk.items()},
        "bias": bias,
        "players": player,
    }


def _player_effects(name: str, yards: pd.DataFrame, league: dict, ref_games: int) -> dict:
    if yards is None or yards.empty:
        return {}
    subset = yards[yards["referee"] == name]
    qb = subset[(subset["position"] == "QB") & (subset["attempts"] > 0)]
    rush = subset[subset["position"].isin(("RB", "FB")) & (subset["carries"] > 0)]
    rec = subset[subset["position"].isin(("WR", "TE")) & (subset["targets"] > 0)]
    qb_mean = _mean(qb["passing_yards"]) if len(qb) else None
    rush_mean = _mean(rush["rushing_yards"]) if len(rush) else None
    rec_mean = _mean(rec["receiving_yards"]) if len(rec) else None
    qb_s = _shrink(qb_mean, len(qb), league.get("qb_pass_yds"))
    rush_s = _shrink(rush_mean, len(rush), league.get("rush_yds"))
    rec_s = _shrink(rec_mean, len(rec), league.get("wr_te_rec_yds"))
    by_pos = []
    for pos, frame, col, min_col, mu in (
        ("QB", qb, "passing_yards", "attempts", league.get("qb_pass_yds")),
        ("RB", rush, "rushing_yards", "carries", league.get("rush_yds")),
        ("WR/TE", rec, "receiving_yards", "targets", league.get("wr_te_rec_yds")),
    ):
        if frame.empty:
            continue
        by_pos.append({
            "position": pos,
            "games": int(frame["game_id"].nunique()),
            "samples": int(len(frame)),
            "avg": _r(_mean(frame[col]), 1),
            "league": _r(mu, 1),
            "bias_pct": _rel(_shrink(_mean(frame[col]), len(frame), mu), mu),
        })
    teams = []
    if not subset.empty:
        team_games = subset.groupby(["team", "game_id"], as_index=False).agg(
            pass_yds=("passing_yards", "sum"),
            rush_yds=("rushing_yards", "sum"),
            rec_yds=("receiving_yards", "sum"),
        )
        league_team = yards.groupby(["team", "game_id"], as_index=False).agg(
            pass_yds=("passing_yards", "sum"),
            rush_yds=("rushing_yards", "sum"),
            rec_yds=("receiving_yards", "sum"),
        )
        mu_pass, mu_rush, mu_rec = _mean(league_team["pass_yds"]), _mean(league_team["rush_yds"]), _mean(league_team["rec_yds"])
        for team, chunk in team_games.groupby("team"):
            if len(chunk) < 3:
                continue
            teams.append({
                "team": team,
                "games": int(len(chunk)),
                "pass_yds": _r(_mean(chunk["pass_yds"]), 1),
                "rush_yds": _r(_mean(chunk["rush_yds"]), 1),
                "rec_yds": _r(_mean(chunk["rec_yds"]), 1),
                "pass_bias_pct": _rel(_shrink(_mean(chunk["pass_yds"]), len(chunk), mu_pass), mu_pass),
                "rush_bias_pct": _rel(_shrink(_mean(chunk["rush_yds"]), len(chunk), mu_rush), mu_rush),
            })
        teams.sort(key=lambda row: abs(row.get("pass_bias_pct") or 0) + abs(row.get("rush_bias_pct") or 0), reverse=True)
        teams = teams[:8]
    top = _top_players(subset, yards)
    return {
        "qb_pass_yds": _r(qb_mean, 1),
        "qb_pass_bias_pct": _rel(qb_s, league.get("qb_pass_yds")),
        "rush_yds": _r(rush_mean, 1),
        "rush_bias_pct": _rel(rush_s, league.get("rush_yds")),
        "rec_yds": _r(rec_mean, 1),
        "rec_bias_pct": _rel(rec_s, league.get("wr_te_rec_yds")),
        "by_position": by_pos,
        "teams": teams,
        "top_players": top,
        "samples": {"qb": int(len(qb)), "rush": int(len(rush)), "rec": int(len(rec)), "ref_games": int(ref_games)},
    }


def _top_players(subset: pd.DataFrame, all_yards: pd.DataFrame) -> list[dict]:
    """Players with 3+ games under this ref, measured against their own baseline.

    A star's raw yards always beat the positional average. The useful number is
    how they did under this crew versus the rest of their own games.
    """
    rows = []
    if subset is None or subset.empty or all_yards is None or all_yards.empty:
        return rows
    specs = (
        ("QB", "passing_yards", "attempts"),
        ("RB", "rushing_yards", "carries"),
        ("WR", "receiving_yards", "targets"),
        ("TE", "receiving_yards", "targets"),
    )
    for pos, col, min_col in specs:
        min_touch = {"attempts": 10, "carries": 5, "targets": 3}[min_col]
        group = subset[(subset["position"] == pos) & (subset[min_col] >= min_touch)]
        universe = all_yards[(all_yards["position"] == pos) & (all_yards[min_col] >= min_touch)]
        if group.empty or universe.empty:
            continue
        stats = group.groupby("player").agg(games=("game_id", "nunique"), avg=(col, "mean"))
        base = universe.groupby("player").agg(career_games=("game_id", "nunique"), career_avg=(col, "mean"))
        stats = stats[stats["games"] >= 5].join(base, how="inner")
        stats = stats[stats["career_games"] >= 12]
        if stats.empty:
            continue
        def _player_bias(row):
            return _rel(_shrink(float(row["avg"]), int(row["games"]), float(row["career_avg"])), float(row["career_avg"]))
        stats["bias_pct"] = stats.apply(_player_bias, axis=1)
        stats["abs"] = stats["bias_pct"].abs() * (stats["games"] ** 0.5)
        for player, row in stats.sort_values("abs", ascending=False).head(3).iterrows():
            rows.append({
                "player": player,
                "position": pos,
                "games": int(row["games"]),
                "avg": _r(row["avg"], 1),
                "career_avg": _r(row["career_avg"], 1),
                "bias_pct": _r(row["bias_pct"], 1),
            })
    rows.sort(key=lambda item: abs(item.get("bias_pct") or 0), reverse=True)
    return rows[:8]


def _backtest(games: pd.DataFrame, penalties: pd.DataFrame) -> dict:
    """Walk-forward: train on prior seasons, test the next. Bets the ref's shrunk lean vs the close."""
    ou_rows = []
    ats_rows = []
    pen_rows = []
    by_season = []
    test_seasons = [2022, 2023, 2024, 2025, 2026]
    for season in test_seasons:
        train = games[(games["season"] < season) & (games["completed"] == True)]  # noqa: E712
        test = games[(games["season"] == season) & (games["completed"] == True)]
        if train.empty or test.empty:
            continue
        mu_over = _rate(train["over"]) or 0.5
        mu_ats = _rate(train["home_ats"]) or 0.5
        mu_flags = _mean(train["flags"]) if "flags" in train.columns else None
        priors = {}
        for name, chunk in train.groupby("referee"):
            priors[name] = {
                "n": int(len(chunk)),
                "over": _shrink(_rate(chunk["over"]), len(chunk), mu_over),
                "home_ats": _shrink(_rate(chunk["home_ats"]), len(chunk), mu_ats),
                "flags": _shrink(_mean(chunk["flags"]) if "flags" in chunk.columns else None, len(chunk), mu_flags),
            }
        ou = _bet_rows(test, priors, "over", "over", mu_over)
        ats = _bet_rows(test, priors, "home_ats", "home_ats", mu_ats)
        ou_rows.extend(ou["bets"])
        ats_rows.extend(ats["bets"])
        high, low = [], []
        if mu_flags is not None:
            for record in test.itertuples(index=False):
                prior = priors.get(record.referee)
                if not prior or prior["n"] < MIN_PRIOR or pd.isna(getattr(record, "flags", None)):
                    continue
                if prior["flags"] is None:
                    continue
                if prior["flags"] >= mu_flags:
                    high.append(float(record.flags))
                else:
                    low.append(float(record.flags))
        pen = {"high_n": len(high), "low_n": len(low), "high_mean": _mean(high) if high else None, "low_mean": _mean(low) if low else None, "p_value": _welch_p(high, low)}
        pen_rows.append(pen)
        by_season.append({
            "season": season,
            "over_under": _summarize(ou["bets"], label="ou"),
            "ats": _summarize(ats["bets"], label="ats"),
            "penalties": {key: _r(value, 3) if isinstance(value, float) else value for key, value in pen.items()},
        })
    ou_sum = _summarize(ou_rows, label="ou")
    ats_sum = _summarize(ats_rows, label="ats")
    all_high, all_low = [], []
    # Rebuild pooled high/low from season chunks is awkward; recompute once.
    pooled = _pooled_penalties(games)
    residual = _total_residual(games)
    verdict = "info_only"
    if (ou_sum.get("significant") and ou_sum.get("roi_110", 0) > 0) or (ats_sum.get("significant") and ats_sum.get("roi_110", 0) > 0):
        verdict = "feeds_sim"
    return {
        "method": "walk-forward: train on all prior seasons, test the next (2022-2026). Bet the shrunk ref lean versus 50% after the close. Pushes dropped. ROI is at -110. Penalty totals are informational (no listed market).",
        "min_prior_games": MIN_PRIOR,
        "shrinkage_k": PRIOR_K,
        "markets": {
            "over_under": ou_sum,
            "ats": ats_sum,
            "penalty_totals": pooled,
            "total_residual": residual,
        },
        "seasons": by_season,
        "verdict": verdict,
    }


def _bet_rows(test: pd.DataFrame, priors: dict, prior_key: str, result_col: str, mu: float) -> dict:
    bets = []
    for record in test.itertuples(index=False):
        prior = priors.get(record.referee)
        if not prior or prior["n"] < MIN_PRIOR:
            continue
        lean = prior.get(prior_key)
        if lean is None:
            continue
        # Always bet the lean; that is the clean test of whether the bias predicts.
        side = "over" if prior_key == "over" and lean >= mu else "under" if prior_key == "over" else "home" if lean >= mu else "away"
        result = getattr(record, result_col)
        if result is pd.NA or (isinstance(result, float) and math.isnan(result)) or result is None:
            continue
        hit = bool(result) if side in {"over", "home"} else (not bool(result))
        bets.append({"hit": hit, "season": int(record.season), "referee": record.referee, "side": side, "prior": _r(lean, 4)})
    return {"bets": bets}


def _summarize(bets: list[dict], label: str) -> dict:
    n = len(bets)
    hits = sum(1 for row in bets if row["hit"])
    misses = n - hits
    hit_rate = hits / n if n else None
    roi = (hits * (100 / 110) - misses) / n if n else None
    p_value = _binom_p(hits, n)
    significant = bool(n >= 80 and p_value is not None and p_value < 0.05 and (hit_rate or 0) > BREAKEVEN_110 and (roi or 0) > 0)
    return {
        "bets": n,
        "hits": hits,
        "misses": misses,
        "hit_rate": _r(hit_rate, 4),
        "roi_110": _r(roi, 4),
        "p_value": _r(p_value, 4),
        "significant": significant,
        "breakeven_110": round(BREAKEVEN_110, 4),
        "note": _market_note(label, hit_rate, roi, p_value, n),
    }


def _market_note(label: str, hit_rate, roi, p_value, n: int) -> str:
    if not n:
        return "No qualifying games."
    market = "overs/unders" if label == "ou" else "ATS"
    hr = f"{hit_rate:.1%}" if hit_rate is not None else "—"
    units = f"{roi:+.1%}" if roi is not None else "—"
    ptxt = f"{p_value:.3f}" if p_value is not None else "—"
    if hit_rate is not None and hit_rate > BREAKEVEN_110 and roi and roi > 0 and p_value is not None and p_value < 0.05:
        return f"Out-of-sample {market} cleared break-even at -110 ({hr} hits, ROI {units}, p={ptxt}, n={n})."
    if hit_rate is not None and abs((hit_rate or 0.5) - 0.5) < 0.02:
        return f"Out-of-sample {market} is a coin flip after the close ({hr} hits, ROI {units}, p={ptxt}, n={n}). Info only."
    return f"Out-of-sample {market} did not clear -110 ({hr} hits, ROI {units}, p={ptxt}, n={n}). Info only."


def _pooled_penalties(games: pd.DataFrame) -> dict:
    highs, lows = [], []
    for season in (2022, 2023, 2024, 2025, 2026):
        train = games[(games["season"] < season) & (games["completed"] == True)]  # noqa: E712
        test = games[(games["season"] == season) & (games["completed"] == True)]
        if "flags" not in test.columns or train.empty:
            continue
        mu = _mean(train["flags"])
        priors = {name: _shrink(_mean(chunk["flags"]), len(chunk), mu) for name, chunk in train.groupby("referee") if len(chunk) >= MIN_PRIOR}
        for record in test.itertuples(index=False):
            prior = priors.get(record.referee)
            if prior is None or pd.isna(getattr(record, "flags", None)):
                continue
            (highs if prior >= mu else lows).append(float(record.flags))
    p_value = _welch_p(highs, lows)
    high_mean, low_mean = _mean(highs) if highs else None, _mean(lows) if lows else None
    significant = bool(p_value is not None and p_value < 0.05 and highs and lows)
    return {
        "method": "High-flag vs low-flag crews from prior seasons, compared on next-season accepted flags. Not a listed sportsbook market.",
        "high_n": len(highs),
        "low_n": len(lows),
        "high_mean": _r(high_mean, 2),
        "low_mean": _r(low_mean, 2),
        "diff": _r((high_mean - low_mean) if high_mean is not None and low_mean is not None else None, 2),
        "p_value": _r(p_value, 4),
        "significant": significant,
        "note": (
            f"High-flag crews averaged {high_mean:.2f} accepted flags vs {low_mean:.2f} for low-flag crews (p={p_value:.3f})."
            if high_mean is not None and low_mean is not None and p_value is not None
            else "Not enough penalty history to test."
        ),
    }


def _total_residual(games: pd.DataFrame) -> dict:
    """Does a ref's prior over-rate predict (actual total - close) out of sample?"""
    xs, ys = [], []
    for season in (2022, 2023, 2024, 2025, 2026):
        train = games[(games["season"] < season) & (games["completed"] == True)]  # noqa: E712
        test = games[(games["season"] == season) & (games["completed"] == True) & games["total_diff"].notna()]
        mu = _rate(train["over"]) or 0.5
        priors = {name: _shrink(_rate(chunk["over"]), len(chunk), mu) for name, chunk in train.groupby("referee") if len(chunk) >= MIN_PRIOR}
        for record in test.itertuples(index=False):
            prior = priors.get(record.referee)
            if prior is None:
                continue
            xs.append(prior - mu)
            ys.append(float(record.total_diff))
    if len(xs) < 80:
        return {"n": len(xs), "slope": None, "r": None, "p_value": None, "note": "Not enough games for a residual test."}
    slope, intercept, r, p_value = _linreg(xs, ys)
    return {
        "n": len(xs),
        "slope": _r(slope, 3),
        "r": _r(r, 3),
        "p_value": _r(p_value, 4),
        "note": (
            f"A 10-pp bump in a ref's prior over-rate predicted {0.10 * slope:.2f} points vs the close (r={r:.3f}, p={p_value:.3f}, n={len(xs)})."
            if slope is not None and p_value is not None
            else "Residual test did not run."
        ),
    }


def _feeds_sim(backtest: dict) -> bool:
    return (backtest or {}).get("verdict") == "feeds_sim"


def _sim_note(feeds: bool, backtest: dict) -> str:
    markets = (backtest or {}).get("markets") or {}
    ou = markets.get("over_under") or {}
    ats = markets.get("ats") or {}
    if feeds:
        return "The out-of-sample edge cleared the close. The sim may nudge plays and totals by at most 2%."
    return (
        "Out-of-sample backtest did not beat the closing line. "
        f"O/U {ou.get('hit_rate') or '—'} hits, ROI {ou.get('roi_110') if ou.get('roi_110') is not None else '—'} at -110. "
        f"ATS {ats.get('hit_rate') or '—'} hits, ROI {ats.get('roi_110') if ats.get('roi_110') is not None else '—'} at -110. "
        "Shown as info only. No sim adjustment."
    )


def _assignments(root: Path, profiles: dict[str, dict], feeds: bool) -> tuple[list[dict], str, list[str]]:
    slate = _slate(root)
    season = int(slate.get("season") or 2026)
    week = int(slate.get("week") or 0)
    fetched, off, fetched_ok = _fetch_zebras(season, week)
    by_game = {(row["away"], row["home"]): row for row in fetched}
    if fetched_ok:
        source = f"Football Zebras week {week} {season}"
    elif week:
        source = f"Week {week} assignments post Wed/Thu (Football Zebras)"
    else:
        source = "Football Zebras"
    kickoffs = slate.get("games") or {}
    games = list(kickoffs.values()) if isinstance(kickoffs, dict) else list(kickoffs)
    games.sort(key=lambda row: str(row.get("kickoff") or row.get("kickoff_ct") or row.get("day") or ""))
    out = []
    for game in games:
        away = _canon(str(game.get("away_team") or game.get("away") or ""))
        home = _canon(str(game.get("home_team") or game.get("home") or ""))
        if not away or not home:
            continue
        item = by_game.get((away, home)) or {}
        referee = item.get("referee") or "TBA"
        profile = profiles.get(referee) or {}
        adj = _sim_adj(profile) if feeds and referee != "TBA" else 0
        out.append({
            "away": away,
            "home": home,
            "game": f"{away}@{home}",
            "referee": referee,
            "day": item.get("day") or game.get("day"),
            "kickoff": game.get("kickoff"),
            "kickoff_ct": game.get("kickoff_ct"),
            "kickoff_et": item.get("kickoff_et") or game.get("kickoff_et"),
            "status": game.get("status_state") or game.get("status"),
            "sim_adj": adj if feeds and referee != "TBA" else 0,
            "ref": {
                "games": profile.get("games"),
                "confidence": profile.get("confidence"),
                "flags_pg": profile.get("flags_pg"),
                "penalty_yards_pg": profile.get("penalty_yards_pg"),
                "home_flags_pg": profile.get("home_flags_pg"),
                "away_flags_pg": profile.get("away_flags_pg"),
                "flag_diff": profile.get("flag_diff"),
                "over_rate": profile.get("over"),
                "home_ats": profile.get("home_ats"),
                "home_win": profile.get("home_win"),
                "points": profile.get("points"),
                "total_vs_close": profile.get("total_vs_close"),
                "plays_pg": profile.get("plays_pg"),
                "bias": profile.get("bias") or {},
                "shrunk": profile.get("shrunk") or {},
            } if referee != "TBA" else {},
        })
    return out, source, off


def _sim_adj(profile: dict) -> float:
    over = ((profile.get("shrunk") or {}).get("over"))
    league_over = 0.5
    if over is None:
        return 0.0
    # Map a 5-pp over lean to the 2% cap.
    raw = (float(over) - league_over) / 0.05 * 0.02
    return max(-0.02, min(0.02, raw))


def _kickoffs(root: Path) -> dict[tuple[str, str], dict]:
    slate = _slate(root)
    found: dict[tuple[str, str], dict] = {}
    for game in slate.get("games") or []:
        away = _canon(str(game.get("away_team") or game.get("away") or ""))
        home = _canon(str(game.get("home_team") or game.get("home") or ""))
        if away and home:
            found[(away, home)] = game
    return found


def _slate(root: Path) -> dict:
    """Current board week and its games, from latest.json plus the week file."""
    data_dirs = (root / "pwa" / "data", root / "data")
    latest: dict = {}
    for folder in data_dirs:
        path = folder / "latest.json"
        if path.exists():
            try:
                latest = json.loads(path.read_text()) or {}
                if latest.get("week"):
                    break
            except Exception:
                continue
    season = int(latest.get("season") or 0)
    week = int(latest.get("week") or 0)
    name = str(latest.get("file") or "")
    paths: list[Path] = []
    if name:
        filename = Path(name).name
        paths.extend(folder / filename for folder in data_dirs)
    if season and week:
        paths.extend(folder / f"week-{season}-{week}.json" for folder in data_dirs)
    if not week:
        newest = None
        for folder in data_dirs:
            for path in folder.glob("week-*-*-*.json"):
                continue
            for path in folder.glob("week-*.json"):
                if path.name.endswith("-review.json") or path.name.endswith("-lab.json"):
                    continue
                match = re.match(r"week-(\d+)-(\d+)\.json$", path.name)
                if not match:
                    continue
                key = (int(match.group(1)), int(match.group(2)))
                if newest is None or key > newest[0]:
                    newest = (key, path)
        if newest:
            season, week = newest[0]
            paths.insert(0, newest[1])
    games = []
    used = None
    for path in paths:
        if not path or not path.exists():
            continue
        try:
            payload = json.loads(path.read_text())
        except Exception:
            continue
        rows = payload.get("games") or []
        if not rows:
            continue
        season = int(payload.get("season") or season or 0)
        week = int(payload.get("week") or week or 0)
        games = rows
        used = path
        break
    return {"season": season or None, "week": week or None, "games": games, "path": used}


def _fetch_zebras(season: int, week: int) -> tuple[list[dict], list[str], bool]:
    if not season or not week:
        return [], [], False
    try:
        import html as html_lib
        import requests
        headers = {
            "User-Agent": "KongHub/1.0 (NFL research board; analysis only; not a browser)",
            "Accept": "text/html",
        }
        text = ""
        for url in _zebras_urls(season, week):
            try:
                response = requests.get(url, timeout=12, headers=headers)
            except Exception:
                continue
            if response.status_code != 200 or len(response.text) < 400:
                continue
            text = response.text
            break
        if not text:
            return [], [], False
        text = re.sub(r"<script[\s\S]*?</script>", " ", text, flags=re.I)
        text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = html_lib.unescape(text)
        text = re.sub(r"\s+", " ", text)
        nicks = "|".join(sorted((re.escape(name) for name in NICK_TO_ABBR), key=len, reverse=True))
        pattern = re.compile(
            rf"\b({nicks})\s+at\s+({nicks})\s+([A-Z][a-z]+(?:\s+[A-Z][a-z'’-]+)+)\s+(\d{{1,2}}(?::\d{{2}})?\s*p\.m\.)",
            re.I,
        )
        rows = []
        seen = set()
        for match in pattern.finditer(text):
            away = NICK_TO_ABBR.get(_nick_key(match.group(1)))
            home = NICK_TO_ABBR.get(_nick_key(match.group(2)))
            referee = re.sub(r"\s+", " ", match.group(3)).strip()
            if not away or not home or not referee or (away, home) in seen:
                continue
            seen.add((away, home))
            rows.append({
                "away": away,
                "home": home,
                "referee": referee,
                "kickoff_et": match.group(4),
            })
        off = []
        off_match = re.search(
            r"((?:[A-Z][a-z]+ [A-Z][a-z]+(?:, |,?\s+and\s+))+[A-Z][a-z]+ [A-Z][a-z]+)\s+are all off this week",
            text,
        )
        if off_match:
            chunk = re.sub(r",?\s+and\s+", ", ", off_match.group(1))
            off = [name.strip(" ,.") for name in chunk.split(",") if name.strip(" ,.")]
        return rows, off, bool(rows)
    except Exception:
        return [], [], False


def _zebras_urls(season: int, week: int) -> list[str]:
    now = datetime.now(TZ)
    months: list[tuple[int, int]] = []
    for year, month in ((now.year, now.month), (season, now.month), (season, now.month - 1), (season, now.month + 1), (season, 11), (season, 12), (season, 9), (season, 10), (season, 1)):
        year, month = int(year), int(month)
        if month < 1:
            year, month = year - 1, 12
        if month > 12:
            year, month = year + 1, 1
        if (year, month) not in months:
            months.append((year, month))
    urls = [ZEBRAS_URL.format(year=year, month=month, week=week) for year, month in months]
    # unique, already ordered
    out = []
    for url in urls:
        if url not in out:
            out.append(url)
    return out


def _nick_key(name: str) -> str:
    text = str(name or "").strip()
    for key in NICK_TO_ABBR:
        if key.lower() == text.lower():
            return key
    return text


def _pbp(cache: Path, year: int) -> pd.DataFrame | None:
    path = cache / f"play_by_play_{year}.parquet"
    if not path.exists():
        try:
            _download(PBP_URL.format(year=year), path)
        except Exception as exc:
            print(f"pbp {year} skipped: {type(exc).__name__}")
            return None
    keep = [name for name in PBP_COLS if _has_col(path, name)]
    return pd.read_parquet(path, columns=keep)


def _download(url: str, dest: Path) -> None:
    import requests
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    response = requests.get(url, timeout=180, headers={"User-Agent": "KongHub/1.0 (NFL research; analysis only)"})
    response.raise_for_status()
    tmp.write_bytes(response.content)
    tmp.replace(dest)


def _has_col(path: Path, name: str) -> bool:
    import pyarrow.parquet as pq
    try:
        return name in pq.read_schema(path).names
    except Exception:
        return True


def _type_bucket(label) -> str:
    text = str(label or "").strip().lower()
    if not text:
        return "other"
    for name, needles in TYPE_BUCKETS:
        if any(needle in text for needle in needles):
            return name
    return "other"


def _assignment_for(document: dict, away: str, home: str) -> dict | None:
    for row in document.get("assignments") or []:
        if row.get("away") == away and row.get("home") == home:
            if not row.get("referee") or row.get("referee") == "TBA":
                return None
            return {
                "name": row.get("referee"),
                "confidence": (row.get("ref") or {}).get("confidence"),
                "flags_pg": (row.get("ref") or {}).get("flags_pg"),
                "over_rate": (row.get("ref") or {}).get("over_rate"),
                "home_ats": (row.get("ref") or {}).get("home_ats"),
                "total_vs_close": (row.get("ref") or {}).get("total_vs_close"),
                "bias": (row.get("ref") or {}).get("bias") or {},
                "feeds_sim": bool(document.get("feeds_sim")),
                "verdict": (document.get("backtest") or {}).get("verdict") or "info_only",
                "sim_adj": row.get("sim_adj") or 0,
                "note": document.get("sim_note"),
            }
    return None


def _split_game(label) -> tuple[str, str]:
    text = str(label or "")
    if "@" not in text:
        return "", ""
    away, home = text.split("@", 1)
    return _canon(away), _canon(home)


def _load_document(root: Path | None = None) -> dict | None:
    root = root or ROOT
    for path in (root / "pwa" / "data" / "referees.json", root / "data" / "referees.json"):
        if path.exists():
            try:
                return json.loads(path.read_text())
            except Exception:
                continue
    return None


def _shrink(value, n, mu, k: int = PRIOR_K):
    if value is None or mu is None:
        return mu
    try:
        n = int(n)
        value = float(value)
        mu = float(mu)
    except (TypeError, ValueError):
        return mu
    if n <= 0:
        return mu
    return (n * value + k * mu) / (n + k)


def _pp(adj, mu):
    if adj is None or mu is None:
        return None
    return _r((adj - mu) * 100, 2)


def _rel(adj, mu):
    if adj is None or not mu:
        return None
    return _r((adj - mu) / mu * 100, 1)


def _confidence(n: int) -> str:
    if n >= 80:
        return "high"
    if n >= 35:
        return "medium"
    return "low"


def _season_span(frame: pd.DataFrame) -> list[int]:
    if frame is None or frame.empty or "season" not in frame.columns:
        return []
    seasons = sorted(int(value) for value in frame["season"].dropna().unique())
    if not seasons:
        return []
    return [seasons[0], seasons[-1]]


def _rate(series) -> float | None:
    if series is None:
        return None
    clean = pd.Series(series).dropna()
    if clean.empty:
        return None
    return float(clean.astype(float).mean())


def _mean(series) -> float | None:
    if series is None:
        return None
    if isinstance(series, (list, tuple)):
        series = pd.Series(series)
    clean = pd.Series(series).dropna()
    if clean.empty:
        return None
    return float(clean.astype(float).mean())


def _pos_mean(yards: pd.DataFrame, positions, col: str, min_stat: str) -> float | None:
    if yards is None or yards.empty or col not in yards.columns:
        return None
    if isinstance(positions, str):
        positions = (positions,)
    frame = yards[yards["position"].isin(positions) & (yards[min_stat] > 0)]
    return _mean(frame[col]) if len(frame) else None


def _r(value, digits: int = 3):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return round(number, digits)


def _binom_p(hits: int, n: int, p0: float = 0.5) -> float | None:
    if n <= 0:
        return None
    se = math.sqrt(p0 * (1 - p0) / n)
    if se == 0:
        return None
    z = (hits / n - p0) / se
    return min(1.0, 2 * _norm_sf(abs(z)))


def _welch_p(a: list[float], b: list[float]) -> float | None:
    if len(a) < 8 or len(b) < 8:
        return None
    m1, m2 = sum(a) / len(a), sum(b) / len(b)
    v1 = sum((x - m1) ** 2 for x in a) / (len(a) - 1)
    v2 = sum((x - m2) ** 2 for x in b) / (len(b) - 1)
    se = math.sqrt(v1 / len(a) + v2 / len(b))
    if se == 0:
        return None
    return min(1.0, 2 * _norm_sf(abs((m1 - m2) / se)))


def _linreg(xs: list[float], ys: list[float]) -> tuple[float, float, float, float]:
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0:
        return 0.0, my, 0.0, 1.0
    slope = sxy / sxx
    intercept = my - slope * mx
    r = sxy / math.sqrt(sxx * syy) if sxx and syy else 0.0
    # t-test for slope, df = n-2, normal approx for large n
    resid = [(y - (intercept + slope * x)) for x, y in zip(xs, ys)]
    sse = sum(value ** 2 for value in resid)
    se = math.sqrt(sse / (n - 2) / sxx) if n > 2 and sxx else 0
    p_value = min(1.0, 2 * _norm_sf(abs(slope / se))) if se else 1.0
    return slope, intercept, r, p_value


def _norm_sf(z: float) -> float:
    return 0.5 * (1 - math.erf(z / math.sqrt(2)))
