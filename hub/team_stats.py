"""Season team offense and defense totals from nflverse play-by-play.

Writes pwa/data/team-stats.json for the matchup view. Rank 1 is best:
most yards or points on offense, fewest yards or points allowed on defense.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from hub.history import NFL_SOURCE, _parquet
from hub.http_client import SourceFetchError
from hub.line_grades import _canon
from hub.nfl_center import PBP_URL
from hub.util import utcnow

COLUMNS = (
    "season", "week", "season_type", "game_id", "game_date",
    "home_team", "away_team", "home_score", "away_score",
    "posteam", "defteam", "play_type",
    "passing_yards", "rushing_yards", "yards_gained",
    "sack", "interception", "fumble_lost", "fumble_forced",
    "third_down_converted", "third_down_failed",
    "qtr", "score_differential",
    "game_seconds_remaining", "drive", "drive_time_of_possession",
)


def publish_team_stats(data_dir, dest, *, season: int = 2026) -> dict:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / "team-stats.json"
    try:
        payload = build(data_dir, season=season)
    except Exception as exc:
        if path.exists():
            return {"file": "team-stats.json", "kept_last_good": True, "error": type(exc).__name__ + ": " + str(exc)}
        raise
    if not payload.get("teams") and path.exists():
        # Keep the last good file when play-by-play did not load.
        return {"file": "team-stats.json", "kept_last_good": True, "error": payload.get("error")}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "file": "team-stats.json",
        "teams": len(payload.get("teams") or {}),
        "through_week": payload.get("through_week"),
        "as_of": payload.get("as_of"),
        "games": payload.get("games"),
    }


def build(data_dir, *, season: int = 2026) -> dict:
    frame = _load_pbp(data_dir, season)
    if frame is None or frame.empty:
        return {
            "season": season,
            "source": "nflverse play-by-play, 2026 regular season",
            "as_of": None,
            "through_week": None,
            "generated_at": utcnow(),
            "games": 0,
            "teams": {},
            "error": "play-by-play unavailable",
        }
    if "season_type" in frame.columns:
        frame = frame[frame["season_type"].isin(["REG", "reg"])]
    if "season" in frame.columns:
        frame = frame[frame["season"] == season]
    if frame.empty:
        return {
            "season": season,
            "source": "nflverse play-by-play, 2026 regular season",
            "as_of": None,
            "through_week": None,
            "generated_at": utcnow(),
            "games": 0,
            "teams": {},
            "error": "no regular-season plays",
        }

    def num(col):
        if col not in frame.columns:
            return pd.Series(0.0, index=frame.index)
        return pd.to_numeric(frame[col], errors="coerce").fillna(0.0)

    frame = frame.copy()
    frame["posteam"] = frame["posteam"].map(lambda v: _canon(str(v)) if pd.notna(v) and str(v) not in ("", "nan") else None)
    frame["defteam"] = frame["defteam"].map(lambda v: _canon(str(v)) if pd.notna(v) and str(v) not in ("", "nan") else None)
    frame["home_team"] = frame["home_team"].map(lambda v: _canon(str(v)) if pd.notna(v) else None)
    frame["away_team"] = frame["away_team"].map(lambda v: _canon(str(v)) if pd.notna(v) else None)

    passing = num("passing_yards")
    rushing = num("rushing_yards")
    sack = num("sack")
    gained = num("yards_gained")
    # Official net passing includes sack yardage (usually negative).
    sack_yards = gained.where(sack >= 1, 0.0)
    frame["pass_net"] = passing + sack_yards
    frame["rush_yds"] = rushing
    frame["ints"] = num("interception")
    frame["fum_lost"] = num("fumble_lost")
    frame["fum_forced"] = num("fumble_forced")
    frame["sacks"] = sack
    frame["third_c"] = num("third_down_converted")
    frame["third_f"] = num("third_down_failed")

    off = defaultdict(lambda: dict(pass_yds=0.0, rush_yds=0.0, giveaways=0.0, third_c=0.0, third_f=0.0))
    deff = defaultdict(lambda: dict(pass_yds=0.0, rush_yds=0.0, takeaways=0.0, sacks=0.0, ints=0.0, ff=0.0, third_c=0.0, third_f=0.0))
    plays = frame[frame["posteam"].notna() & frame["defteam"].notna()]
    if not plays.empty:
        off_g = plays.groupby("posteam", dropna=False)
        def_g = plays.groupby("defteam", dropna=False)
        for team, block in off_g:
            off[team]["pass_yds"] = float(block["pass_net"].sum())
            off[team]["rush_yds"] = float(block["rush_yds"].sum())
            off[team]["giveaways"] = float(block["ints"].sum() + block["fum_lost"].sum())
            off[team]["third_c"] = float(block["third_c"].sum())
            off[team]["third_f"] = float(block["third_f"].sum())
        for team, block in def_g:
            deff[team]["pass_yds"] = float(block["pass_net"].sum())
            deff[team]["rush_yds"] = float(block["rush_yds"].sum())
            deff[team]["takeaways"] = float(block["ints"].sum() + block["fum_lost"].sum())
            deff[team]["sacks"] = float(block["sacks"].sum())
            deff[team]["ints"] = float(block["ints"].sum())
            deff[team]["ff"] = float(block["fum_forced"].sum())
            deff[team]["third_c"] = float(block["third_c"].sum())
            deff[team]["third_f"] = float(block["third_f"].sum())

    points = defaultdict(lambda: dict(for_=0.0, against=0.0, games=0))
    games = frame.drop_duplicates("game_id")
    for rec in games.itertuples(index=False):
        home = rec.home_team
        away = rec.away_team
        if not home or not away:
            continue
        hs = float(rec.home_score or 0)
        aws = float(rec.away_score or 0)
        points[home]["for_"] += hs
        points[home]["against"] += aws
        points[home]["games"] += 1
        points[away]["for_"] += aws
        points[away]["against"] += hs
        points[away]["games"] += 1

    teams = sorted(set(points) | set(off) | set(deff))
    off_ypg, off_ppg, def_ypg, def_ppg = {}, {}, {}, {}
    rows = {}
    for team in teams:
        g = points[team]["games"] or 1
        o = off[team]
        d = deff[team]
        o_total = o["pass_yds"] + o["rush_yds"]
        d_total = d["pass_yds"] + d["rush_yds"]
        off_ypg[team] = o_total / g
        off_ppg[team] = points[team]["for_"] / g
        def_ypg[team] = d_total / g
        def_ppg[team] = points[team]["against"] / g
        third_off = o["third_c"] + o["third_f"]
        third_def = d["third_c"] + d["third_f"]
        rows[team] = {
            "team": team,
            "games": int(points[team]["games"]),
            "off": {
                "ypg": _r(o_total / g, 1),
                "pass_ypg": _r(o["pass_yds"] / g, 1),
                "rush_ypg": _r(o["rush_yds"] / g, 1),
                "ppg": _r(points[team]["for_"] / g, 1),
                "giveaways": int(round(o["giveaways"])),
                "giveaways_pg": _r(o["giveaways"] / g, 2),
                "third_down_pct": _r(o["third_c"] / third_off, 3) if third_off else None,
            },
            "def": {
                "ypg": _r(d_total / g, 1),
                "pass_ypg": _r(d["pass_yds"] / g, 1),
                "rush_ypg": _r(d["rush_yds"] / g, 1),
                "ppg": _r(points[team]["against"] / g, 1),
                "sacks": int(round(d["sacks"])),
                "ints": int(round(d["ints"])),
                "forced_fumbles": int(round(d["ff"])),
                "takeaways": int(round(d["takeaways"])),
                "takeaways_pg": _r(d["takeaways"] / g, 2),
                "third_down_pct": _r(d["third_c"] / third_def, 3) if third_def else None,
            },
            "to_diff": int(round(d["takeaways"] - o["giveaways"])),
        }

    yds_off = _ranks(off_ypg, True)
    pts_off = _ranks(off_ppg, True)
    yds_def = _ranks(def_ypg, False)
    pts_def = _ranks(def_ppg, False)
    pass_off = _ranks({team: off[team]["pass_yds"] / max(1, points[team]["games"]) for team in rows}, True)
    rush_off = _ranks({team: off[team]["rush_yds"] / max(1, points[team]["games"]) for team in rows}, True)
    pass_def = _ranks({team: deff[team]["pass_yds"] / max(1, points[team]["games"]) for team in rows}, False)
    rush_def = _ranks({team: deff[team]["rush_yds"] / max(1, points[team]["games"]) for team in rows}, False)
    for team, row in rows.items():
        row["off"]["yds_rank"] = yds_off[team]
        row["off"]["pts_rank"] = pts_off[team]
        row["off"]["pass_ypg_rank"] = pass_off[team]
        row["off"]["rush_ypg_rank"] = rush_off[team]
        row["def"]["yds_rank"] = yds_def[team]
        row["def"]["pts_rank"] = pts_def[team]
        row["def"]["pass_ypg_rank"] = pass_def[team]
        row["def"]["rush_ypg_rank"] = rush_def[team]
    _attach_pace(frame, points, rows)

    as_of = None
    if "game_date" in games.columns and games["game_date"].notna().any():
        as_of = str(pd.to_datetime(games["game_date"]).max().date())
    through = int(frame["week"].max()) if "week" in frame.columns and frame["week"].notna().any() else None
    return {
        "season": season,
        "source": "nflverse play-by-play, 2026 regular season",
        "as_of": as_of,
        "through_week": through,
        "generated_at": utcnow(),
        "games": int(frame["game_id"].nunique()) if "game_id" in frame.columns else int(len(games)),
        "teams": rows,
    }


def _load_pbp(data_dir, season: int) -> pd.DataFrame | None:
    data_dir = Path(data_dir)
    url = PBP_URL.format(year=season)
    frame = None
    try:
        frame = _parquet(data_dir, url, NFL_SOURCE)
    except (SourceFetchError, OSError, ValueError, TypeError):
        frame = None
    if frame is None:
        for cache in (
            data_dir / "cache" / "refs" / f"play_by_play_{season}.parquet",
            data_dir / "cache" / "http" / f"play_by_play_{season}.parquet",
        ):
            if cache.exists():
                frame = pd.read_parquet(cache)
                break
    if frame is None:
        return None
    keep = list(dict.fromkeys(name for name in COLUMNS if name in frame.columns))
    return frame[keep]


def _r(value, digits):
    return round(float(value), digits)


def _ranks(values: dict, higher_is_better: bool) -> dict:
    ordered = sorted(values, key=lambda team: ((-values[team] if higher_is_better else values[team]), team))
    out = {}
    prev = None
    for i, team in enumerate(ordered, 1):
        if prev is not None and values[team] == values[prev]:
            out[team] = out[prev]
        else:
            out[team] = i
        prev = team
    return out


def _attach_pace(frame: pd.DataFrame, points: dict, rows: dict) -> None:
    """Plays/g, seconds per play, neutral pace, and time of possession."""
    top_sec = defaultdict(float)
    if "drive_time_of_possession" in frame.columns and "drive" in frame.columns:
        drives = frame.dropna(subset=["posteam", "game_id", "drive"]).drop_duplicates(["game_id", "drive", "posteam"])
        for rec in drives.itertuples(index=False):
            team = rec.posteam
            sec = _top_seconds(getattr(rec, "drive_time_of_possession", None))
            if team and sec:
                top_sec[team] += sec
    scrimmage = frame
    if "play_type" in frame.columns:
        scrimmage = frame[frame["play_type"].isin(["pass", "run"])]
    plays = scrimmage.groupby("posteam").size().to_dict() if "posteam" in scrimmage.columns and not scrimmage.empty else {}
    neutral = scrimmage
    if "qtr" in scrimmage.columns:
        qtr = pd.to_numeric(scrimmage["qtr"], errors="coerce")
        neutral = scrimmage[qtr <= 3]
    if "score_differential" in neutral.columns and not neutral.empty:
        sd = pd.to_numeric(neutral["score_differential"], errors="coerce").abs()
        neutral = neutral[sd <= 8]
    n_plays = neutral.groupby("posteam").size().to_dict() if "posteam" in neutral.columns and not neutral.empty else {}
    n_sec = _neutral_seconds(neutral)
    plays_pg, sec_play, n_pg, n_spp, top = {}, {}, {}, {}, {}
    for team, row in rows.items():
        g = max(1, points[team]["games"] or row.get("games") or 1)
        pcount = float(plays.get(team) or 0)
        t = float(top_sec.get(team) or 0)
        np_ = float(n_plays.get(team) or 0)
        plays_pg[team] = pcount / g
        top[team] = t / g
        sec_play[team] = (t / pcount) if pcount else 0.0
        n_pg[team] = np_ / g
        if team in n_sec and n_sec[team][1] >= 8:
            n_spp[team] = n_sec[team][0] / n_sec[team][1]
        else:
            n_spp[team] = sec_play[team]
    r_plays = _ranks(plays_pg, True)
    r_sec = _ranks({k: v for k, v in sec_play.items() if v}, False)
    r_nplays = _ranks(n_pg, True)
    r_nsec = _ranks({k: v for k, v in n_spp.items() if v}, False)
    r_top = _ranks(top, True)
    for team, row in rows.items():
        row["pace"] = {
            "plays_pg": _r(plays_pg[team], 1),
            "plays_pg_rank": r_plays.get(team),
            "sec_per_play": _r(sec_play[team], 1) if sec_play[team] else None,
            "sec_per_play_rank": r_sec.get(team),
            "neutral_plays_pg": _r(n_pg[team], 1),
            "neutral_plays_pg_rank": r_nplays.get(team),
            "neutral_sec_per_play": _r(n_spp[team], 1) if n_spp[team] else None,
            "neutral_sec_per_play_rank": r_nsec.get(team),
            "top_sec": _r(top[team], 0) if top[team] else None,
            "top": _fmt_clock(top[team]) if top[team] else None,
            "top_rank": r_top.get(team),
        }


def _neutral_seconds(plays: pd.DataFrame) -> dict:
    """Average elapsed clock between consecutive scrimmage plays, per posteam."""
    if plays.empty or "game_seconds_remaining" not in plays.columns or "game_id" not in plays.columns:
        return {}
    block = plays.dropna(subset=["posteam", "game_id"]).copy()
    if block.empty:
        return {}
    block["_gs"] = pd.to_numeric(block["game_seconds_remaining"], errors="coerce")
    block = block.dropna(subset=["_gs"]).sort_values(["game_id", "_gs"], ascending=[True, False])
    prev = block.groupby("game_id")["_gs"].shift(1)
    dur = (prev - block["_gs"]).clip(lower=0, upper=50)
    out = {}
    grouped = pd.DataFrame({"team": block["posteam"], "dur": dur}).dropna().groupby("team")
    for team, part in grouped:
        out[team] = (float(part["dur"].sum()), int(len(part)))
    return out


def _top_seconds(value) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip().replace(";", ":")
    if not text or text.lower() in {"nan", "none"}:
        return None
    parts = text.split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        return float(text)
    except (TypeError, ValueError):
        return None


def _fmt_clock(seconds: float) -> str:
    total = int(round(seconds))
    return f"{total // 60}:{total % 60:02d}"
