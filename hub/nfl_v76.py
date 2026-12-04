"""v76: per-team coaches pack — HC / OC / DC tendencies.

Head-coach names come from nflverse games (home_coach/away_coach, 1999-present).
Coordinator names are not in nflverse; they come from hub/coaches_2026.json, a
curated 2026 table with sources and current-stint start years.

Windows:
  season  — this season, regular-season weeks before the target week
  last3   — the team's last three completed games in that sample
  all     — HC: career games with that coach (points from 1999, play tendencies
            from 2018 on). OC/DC: current stint with this team only, from
            *_since through the latest completed week.

Man/zone and some FTN fields exist only where nflverse published them.
2026 pbp_participation may be missing; the pack labels that gap and will not
feed prior-year coverage into the sim.
"""

from __future__ import annotations

import io
import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from hub.pressure_rates import team as canon_team

SCHEDULE_URL = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.parquet"
BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
URLS = {
    "pbp": BASE + "pbp/play_by_play_{year}.parquet",
    "ftn": BASE + "ftn_charting/ftn_charting_{year}.parquet",
    "part": BASE + "pbp_participation/pbp_participation_{year}.parquet",
}
STAFF_PATH = Path(__file__).with_name("coaches_2026.json")
TENDENCY_FROM = 2018
CHARTING_FROM = 2022
ALIAS = {"LA": "LAR", "STL": "LAR", "SD": "LAC", "OAK": "LV", "JAC": "JAX", "WSH": "WAS"}

GAMES_COLS = [
    "game_id", "season", "game_type", "week", "gameday",
    "home_team", "away_team", "home_score", "away_score",
    "home_coach", "away_coach",
]
PBP_WANT = [
    "game_id", "play_id", "season", "week", "season_type", "game_date",
    "posteam", "defteam", "home_team", "away_team",
    "play_type", "pass", "rush", "qb_dropback", "sack", "pass_attempt",
    "complete_pass", "passing_yards", "rushing_yards", "yards_gained",
    "epa", "success", "down", "ydstogo", "qtr", "yardline_100",
    "shotgun", "no_huddle", "xpass", "pass_oe", "wp",
    "fourth_down_converted", "fourth_down_failed",
    "game_seconds_remaining", "play_action", "offense_personnel",
    "qb_kneel", "penalty",
]
FTN_WANT = [
    "nflverse_game_id", "nflverse_play_id", "n_blitzers", "n_pass_rushers",
    "is_motion", "is_play_action", "ftn_motion", "ftn_play_action",
    "out_of_pocket",
]
PART_WANT = [
    "nflverse_game_id", "play_id", "defense_man_zone_type", "defense_coverage_type",
    "offense_personnel", "offense_formation", "number_of_pass_rushers", "was_pressure",
]


def _club(value) -> str | None:
    text = canon_team(value) if value else None
    if not text:
        return None
    return ALIAS.get(text, text)


def _rnd(value, digits=3):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _mean(series) -> float | None:
    if series is None or len(series) == 0:
        return None
    s = pd.to_numeric(series, errors="coerce").dropna()
    if s.empty:
        return None
    return float(s.mean())


def _rate(flag, n=None) -> float | None:
    if flag is None or len(flag) == 0:
        return None
    s = pd.to_numeric(flag, errors="coerce").fillna(0)
    if n is None:
        n = len(s)
    if n <= 0:
        return None
    return float(s.sum() / n)


def _loader(data_dir):
    def load(kind: str, year=None, columns=None):
        url = SCHEDULE_URL if kind == "games" else URLS[kind].format(year=year)
        body = None
        if data_dir is not None:
            try:
                from hub.history import NFL_SOURCE
                from hub.http_client import fetch
                body = fetch(url, data_dir=data_dir, source=NFL_SOURCE, timeout=180).body
            except Exception:
                body = None
        if body is None:
            import requests
            res = requests.get(url, timeout=180)
            res.raise_for_status()
            body = res.content
        # Keep only columns that exist so older seasons don't crash.
        import pyarrow.parquet as pq
        schema = pq.read_schema(io.BytesIO(body))
        names = set(schema.names)
        use = [c for c in (columns or []) if c in names] if columns else None
        return pd.read_parquet(io.BytesIO(body), columns=use), sorted(names)
    return load


def load_staff() -> dict:
    return json.loads(STAFF_PATH.read_text(encoding="utf-8"))


def _reg(games: pd.DataFrame) -> pd.DataFrame:
    g = games.copy()
    g["game_type"] = g["game_type"].astype(str).str.upper()
    return g[g["game_type"].isin(["REG", "REGULAR"])].copy()


def _team_games(games: pd.DataFrame, club: str) -> pd.DataFrame:
    home = games["home_team"].map(_club)
    away = games["away_team"].map(_club)
    part = games[(home == club) | (away == club)].copy()
    part["club"] = club
    part["is_home"] = home.loc[part.index] == club
    part["pts_for"] = part.apply(lambda r: r["home_score"] if r["is_home"] else r["away_score"], axis=1)
    part["pts_against"] = part.apply(lambda r: r["away_score"] if r["is_home"] else r["home_score"], axis=1)
    part["coach"] = part.apply(lambda r: r["home_coach"] if r["is_home"] else r["away_coach"], axis=1)
    return part


def _window_games(team_games: pd.DataFrame, season: int, week: int, since: int | None, last_n: int | None):
    frame = team_games[(team_games["season"] < season) | ((team_games["season"] == season) & (team_games["week"] < week))]
    if since is not None:
        frame = frame[frame["season"] >= since]
    frame = frame.sort_values(["season", "week", "gameday"])
    if last_n:
        frame = frame.tail(last_n)
    return frame


def _score_block(frame: pd.DataFrame) -> dict:
    if frame is None or frame.empty:
        return {"games": 0}
    return {
        "games": int(len(frame)),
        "pts_for": _rnd(_mean(frame["pts_for"]), 2),
        "pts_against": _rnd(_mean(frame["pts_against"]), 2),
        "from": None if frame["gameday"].isna().all() else str(frame["gameday"].min())[:10],
        "to": None if frame["gameday"].isna().all() else str(frame["gameday"].max())[:10],
    }


def _personnel_share(series) -> dict | None:
    if series is None or series.dropna().empty:
        return None
    def bucket(val: str) -> str | None:
        text = str(val)
        rb = te = wr = None
        import re
        m = re.search(r"(\d+)\s*RB", text, re.I)
        if m:
            rb = int(m.group(1))
        m = re.search(r"(\d+)\s*TE", text, re.I)
        if m:
            te = int(m.group(1))
        m = re.search(r"(\d+)\s*WR", text, re.I)
        if m:
            wr = int(m.group(1))
        if rb is None or te is None:
            return None
        return f"{rb}{te}{wr if wr is not None else ''}"
    labels = series.dropna().map(bucket).dropna()
    if labels.empty:
        return None
    counts = labels.value_counts(normalize=True).head(4)
    return {k: _rnd(v, 3) for k, v in counts.items()}



def _fourth_down_rate(plays: pd.DataFrame):
    """Go rate = go / (go + punt + FG attempt) on 4th down.

    Excludes kneels, spikes, no-plays, and other non-opportunity plays.
    """
    if plays is None or plays.empty or "down" not in plays.columns or "play_type" not in plays.columns:
        return None, 0, 0
    fourth = plays[pd.to_numeric(plays["down"], errors="coerce").eq(4)].copy()
    typ = fourth["play_type"].astype(str).str.lower()
    skip = {"no_play", "qb_kneel", "kneel", "qb_spike", "spike", "timeout", "extra_point", "kickoff", "xp_kick"}
    fourth = fourth[~typ.isin(skip)]
    if "qb_kneel" in fourth.columns:
        fourth = fourth[pd.to_numeric(fourth["qb_kneel"], errors="coerce").fillna(0).ne(1)]
    if fourth.empty:
        return None, 0, 0
    typ = fourth["play_type"].astype(str).str.lower()
    go = typ.isin(["pass", "run"])
    punt = typ.eq("punt")
    fg = typ.isin(["field_goal", "fg"])
    denom = int((go | punt | fg).sum())
    goes = int(go.sum())
    if denom <= 0:
        return None, 0, goes
    return float(goes / denom), denom, goes


def _play_block(plays: pd.DataFrame, side: str) -> dict:
    """side is 'off' or 'def' — plays already filtered to that team as posteam/defteam."""
    if plays is None or plays.empty:
        return {"plays": 0}
    scrim = plays[plays["play_type"].isin(["pass", "run"])].copy() if "play_type" in plays.columns else plays
    n = len(scrim)
    out = {"plays": int(n)}
    rate, denom, goes = _fourth_down_rate(plays)
    if denom:
        out["fourth_agg"] = _rnd(rate, 3)
        out["fourth_n"] = int(denom)
        out["fourth_go"] = int(goes)
    if n == 0:
        return out
    is_pass = None
    if "pass" in scrim.columns:
        is_pass = pd.to_numeric(scrim["pass"], errors="coerce").fillna(0).eq(1)
    elif "play_type" in scrim.columns:
        is_pass = scrim["play_type"].astype(str).eq("pass")
    if is_pass is not None:
        out["pass_rate"] = _rnd(_rate(is_pass.astype(int)), 3)
    if "pass_oe" in scrim.columns and is_pass is not None:
        # nflfastR pass_oe is percentage points.
        out["proe"] = _rnd(_mean(scrim["pass_oe"]), 2)
    if "down" in scrim.columns and is_pass is not None:
        early = scrim[pd.to_numeric(scrim["down"], errors="coerce").isin([1, 2])]
        if len(early):
            ep = pd.to_numeric(early["pass"], errors="coerce").fillna(0).eq(1) if "pass" in early.columns else early["play_type"].eq("pass")
            out["early_down_pass"] = _rnd(_rate(ep.astype(int)), 3)
    if "shotgun" in scrim.columns:
        out["shotgun"] = _rnd(_mean(pd.to_numeric(scrim["shotgun"], errors="coerce")), 3)
    if "no_huddle" in scrim.columns:
        out["no_huddle"] = _rnd(_mean(pd.to_numeric(scrim["no_huddle"], errors="coerce")), 3)
    pa_col = next((c for c in ("play_action", "is_play_action", "ftn_play_action") if c in scrim.columns), None)
    if pa_col and is_pass is not None:
        out["play_action"] = _rnd(_mean(pd.to_numeric(scrim.loc[is_pass, pa_col], errors="coerce")), 3)
    mo_col = next((c for c in ("is_motion", "ftn_motion") if c in scrim.columns), None)
    if mo_col:
        out["motion"] = _rnd(_mean(pd.to_numeric(scrim[mo_col], errors="coerce")), 3)
    if "offense_personnel" in scrim.columns:
        out["personnel"] = _personnel_share(scrim["offense_personnel"])
    if "yardline_100" in scrim.columns and is_pass is not None:
        rz = scrim[pd.to_numeric(scrim["yardline_100"], errors="coerce") <= 20]
        if len(rz):
            rp = pd.to_numeric(rz["pass"], errors="coerce").fillna(0).eq(1) if "pass" in rz.columns else rz["play_type"].eq("pass")
            out["rz_pass"] = _rnd(_rate(rp.astype(int)), 3)
            out["rz_n"] = int(len(rz))
    # Pace: scrimmage plays per game.
    if "game_id" in scrim.columns:
        out["plays_pg"] = _rnd(n / max(scrim["game_id"].nunique(), 1), 1)
    if "epa" in scrim.columns:
        out["epa_play"] = _rnd(_mean(scrim["epa"]), 3)
    if "success" in scrim.columns:
        out["success"] = _rnd(_mean(pd.to_numeric(scrim["success"], errors="coerce")), 3)
    if "yards_gained" in scrim.columns and "game_id" in scrim.columns:
        yds = pd.to_numeric(scrim["yards_gained"], errors="coerce").fillna(0)
        out["yds_pg"] = _rnd(float(yds.sum()) / max(scrim["game_id"].nunique(), 1), 1)
    # Pass / run results
    if is_pass is not None:
        passing = scrim[is_pass]
        running = scrim[~is_pass]
        if len(passing):
            if "epa" in passing.columns:
                out["epa_pass"] = _rnd(_mean(passing["epa"]), 3)
            if "success" in passing.columns:
                out["success_pass"] = _rnd(_mean(pd.to_numeric(passing["success"], errors="coerce")), 3)
            att = passing
            if "sack" in passing.columns:
                att = passing[pd.to_numeric(passing["sack"], errors="coerce").fillna(0).ne(1)]
                out["sack_rate"] = _rnd(_mean(pd.to_numeric(passing["sack"], errors="coerce")), 3)
            if "passing_yards" in att.columns and len(att):
                out["ypa"] = _rnd(float(pd.to_numeric(att["passing_yards"], errors="coerce").fillna(0).sum()) / len(att), 2)
            elif "yards_gained" in att.columns and len(att):
                out["ypa"] = _rnd(_mean(att["yards_gained"]), 2)
        if len(running) and "yards_gained" in running.columns:
            out["ypc"] = _rnd(_mean(running["yards_gained"]), 2)
            if "epa" in running.columns:
                out["epa_run"] = _rnd(_mean(running["epa"]), 3)
            if "success" in running.columns:
                out["success_run"] = _rnd(_mean(pd.to_numeric(running["success"], errors="coerce")), 3)
    if "n_blitzers" in scrim.columns:
        drops = scrim
        if "qb_dropback" in scrim.columns:
            drops = scrim[pd.to_numeric(scrim["qb_dropback"], errors="coerce").fillna(0).eq(1)]
        if len(drops):
            blitz = pd.to_numeric(drops["n_blitzers"], errors="coerce").fillna(0).gt(0)
            out["blitz"] = _rnd(_rate(blitz.astype(int)), 3)
            out["blitz_n"] = int(len(drops))
            if "n_pass_rushers" in drops.columns:
                out["rushers"] = _rnd(_mean(drops["n_pass_rushers"]), 2)
                out["plus_rush"] = _rnd(_rate(pd.to_numeric(drops["n_pass_rushers"], errors="coerce").fillna(0).ge(5).astype(int)), 3)
    if "was_pressure" in scrim.columns:
        drops = scrim
        if "qb_dropback" in scrim.columns:
            drops = scrim[pd.to_numeric(scrim["qb_dropback"], errors="coerce").fillna(0).eq(1)]
        tagged = drops[drops["was_pressure"].notna()] if len(drops) else drops
        if len(tagged):
            flag = tagged["was_pressure"].astype(str).str.lower().isin(["true", "1", "1.0"])
            out["pressure"] = _rnd(_rate(flag.astype(int)), 3)
            out["pressure_n"] = int(len(tagged))
    if "defense_man_zone_type" in scrim.columns:
        drops = scrim
        if "qb_dropback" in scrim.columns:
            drops = scrim[pd.to_numeric(scrim["qb_dropback"], errors="coerce").fillna(0).eq(1)]
        tagged = drops[drops["defense_man_zone_type"].notna()] if len(drops) else drops
        if len(tagged):
            typ = tagged["defense_man_zone_type"].astype(str).str.lower()
            man = typ.str.contains("man")
            zone = typ.str.contains("zone")
            labeled = int((man | zone).sum())
            if labeled:
                out["man"] = _rnd(float(man.sum()) / labeled, 3)
                out["zone"] = _rnd(float(zone.sum()) / labeled, 3)
                out["coverage_n"] = labeled
        if "defense_coverage_type" in scrim.columns:
            cov = tagged["defense_coverage_type"].dropna().astype(str).str.upper().value_counts(normalize=True).head(4) if len(tagged) else None
            if cov is not None and len(cov):
                out["coverage"] = {k: _rnd(v, 3) for k, v in cov.items()}
    return out


def _merge_charting(pbp: pd.DataFrame, extra: pd.DataFrame | None, game_col: str, play_col: str) -> pd.DataFrame:
    if extra is None or extra.empty:
        return pbp
    frame = extra.copy()
    if game_col not in frame.columns or play_col not in frame.columns:
        return pbp
    frame["game_id"] = frame[game_col].astype(str)
    frame["play_id"] = pd.to_numeric(frame[play_col], errors="coerce")
    pbp = pbp.copy()
    pbp["play_id"] = pd.to_numeric(pbp["play_id"], errors="coerce")
    keep = [c for c in frame.columns if c not in pbp.columns or c in ("game_id", "play_id")]
    return pbp.merge(frame[keep], on=["game_id", "play_id"], how="left")


def _plays_for(pbp: pd.DataFrame, game_ids, club: str, side: str) -> pd.DataFrame:
    if pbp is None or pbp.empty or not len(game_ids):
        return pbp.iloc[0:0].copy() if pbp is not None else pd.DataFrame()
    col = "posteam_c" if side == "off" else "defteam_c"
    if col not in pbp.columns:
        return pbp.iloc[0:0].copy()
    return pbp[pbp["game_id"].isin(game_ids) & (pbp[col] == club)].copy()


def _combine(score: dict, plays: dict, labels: dict | None = None) -> dict:
    row = {**score, **{k: v for k, v in plays.items() if k != "plays" or "plays" not in score}}
    if plays.get("plays") is not None:
        row["plays"] = plays["plays"]
    if labels:
        row.update({k: v for k, v in labels.items() if v})
    return row


def build(season: int, week: int, data_dir=None) -> dict:
    missing: list[str] = []
    sources = {
        "staff": f"hub/coaches_2026.json, checked {(json.loads(STAFF_PATH.read_text()) or {}).get('checked')}",
        "head_coaches": "nflverse schedules/games.parquet home_coach and away_coach, 1999-present",
        "points": "nflverse games scores; career points include all regular-season games with that head coach back to 1999",
        "tendencies": f"nflverse play_by_play from {TENDENCY_FROM} through {season}, weeks before {week}; pass_oe, early-down pass, 4th-down go rate, shotgun, no-huddle, pace, EPA, success, YPA/YPC, red-zone pass",
        "charting": "nflverse ftn_charting n_blitzers / n_pass_rushers and motion / play-action when those columns exist",
        "coverage": "nflverse pbp_participation defense_man_zone_type and defense_coverage_type where published",
        "stints": "OC/DC all-time is the current stint with this team only, from the curated since-year. Prior jobs are not included.",
    }
    load = _loader(data_dir)
    staff_doc = load_staff()
    staff = staff_doc.get("teams") or {}

    try:
        games, _ = load("games", columns=GAMES_COLS)
    except Exception as exc:
        missing.append(f"games: {type(exc).__name__}: {str(exc)[:160]}")
        return {"teams": {}, "sources": sources, "missing": missing, "staff_sources": staff_doc.get("sources")}

    for col in ("home_team", "away_team"):
        games[col] = games[col].map(_club)
    games = _reg(games)
    games["week"] = pd.to_numeric(games["week"], errors="coerce")
    games["season"] = pd.to_numeric(games["season"], errors="coerce")

    years_needed = list(range(TENDENCY_FROM, season + 1))
    pbp_parts = []
    ftn_parts = []
    part_parts = []
    part_years = []
    for year in years_needed:
        try:
            frame, names = load("pbp", year, PBP_WANT)
            if "season_type" in frame.columns:
                frame = frame[frame["season_type"].astype(str).str.upper().eq("REG")].copy()
            pbp_parts.append(frame)
        except Exception as exc:
            missing.append(f"pbp {year}: {type(exc).__name__}: {str(exc)[:140]}")
        if year >= CHARTING_FROM:
            try:
                frame, names = load("ftn", year, FTN_WANT)
                ftn_parts.append((year, frame, names))
            except Exception as exc:
                missing.append(f"ftn {year}: {type(exc).__name__}: {str(exc)[:140]}")
            try:
                frame, names = load("part", year, PART_WANT)
                part_parts.append((year, frame, names))
                part_years.append(year)
            except Exception as exc:
                missing.append(f"participation {year}: {type(exc).__name__}: {str(exc)[:140]}")

    pbp = pd.concat(pbp_parts, ignore_index=True) if pbp_parts else pd.DataFrame()
    if not pbp.empty:
        pbp["posteam_c"] = pbp["posteam"].map(_club) if "posteam" in pbp.columns else None
        pbp["defteam_c"] = pbp["defteam"].map(_club) if "defteam" in pbp.columns else None
        pbp["game_id"] = pbp["game_id"].astype(str)
        if "play_id" in pbp.columns:
            pbp["play_id"] = pd.to_numeric(pbp["play_id"], errors="coerce")
        if "week" in pbp.columns:
            pbp["week"] = pd.to_numeric(pbp["week"], errors="coerce")
        if "season" in pbp.columns:
            pbp["season"] = pd.to_numeric(pbp["season"], errors="coerce")

    if ftn_parts and not pbp.empty:
        frames = []
        for year, frame, names in ftn_parts:
            frames.append(frame)
        if frames:
            ftn = pd.concat(frames, ignore_index=True)
            pbp = _merge_charting(pbp, ftn, "nflverse_game_id", "nflverse_play_id")

    if part_parts and not pbp.empty:
        frames = []
        for year, frame, names in part_parts:
            frames.append(frame)
        if frames:
            part = pd.concat(frames, ignore_index=True)
            play_col = "play_id" if "play_id" in part.columns else "nflverse_play_id"
            pbp = _merge_charting(pbp, part, "nflverse_game_id", play_col)

    coverage_years = part_years
    if season not in coverage_years:
        sources["coverage_gap"] = (
            f"No pbp_participation file for {season} in this run. Man/zone and coverage "
            f"types are shown only for seasons that loaded ({coverage_years or 'none'}) and "
            "are not fed into the sim."
        )

    teams_out: dict[str, dict] = {}
    clubs = sorted({c for c in list(games["home_team"]) + list(games["away_team"]) if c})
    # Keep current 32 plus any still-active aliases already canonicalized.
    clubs = [c for c in clubs if c in staff or c in {
        "ARI","ATL","BAL","BUF","CAR","CHI","CIN","CLE","DAL","DEN","DET","GB",
        "HOU","IND","JAX","KC","LAC","LAR","LV","MIA","MIN","NE","NO","NYG",
        "NYJ","PHI","PIT","SEA","SF","TB","TEN","WAS",
    }]

    for club in clubs:
        info = staff.get(club) or {}
        tg = _team_games(games, club)
        # Current HC from the most recent game before the target week, else staff.
        recent = _window_games(tg, season, week, None, None)
        hc_name = None
        if not recent.empty and recent.iloc[-1].get("coach"):
            hc_name = str(recent.iloc[-1]["coach"]).strip()
        if not hc_name:
            hc_name = info.get("hc")
        oc_name, oc_since = info.get("oc"), info.get("oc_since")
        dc_name, dc_since = info.get("dc"), info.get("dc_since")

        season_g = _window_games(tg, season, week, season, None)
        last3_g = _window_games(tg, season, week, None, 3)
        # HC career: every regular-season game this coach has been on either sideline.
        if hc_name:
            career_g = _reg(games)
            career_g = career_g[
                career_g["home_coach"].fillna("").eq(hc_name) | career_g["away_coach"].fillna("").eq(hc_name)
            ].copy()
            career_g = career_g[(career_g["season"] < season) | ((career_g["season"] == season) & (career_g["week"] < week))]
            # Points with this coach: need pts for/against relative to the coach's team.
            rows = []
            for _, g in career_g.iterrows():
                if str(g.get("home_coach") or "") == hc_name:
                    rows.append({"season": g["season"], "week": g["week"], "gameday": g.get("gameday"),
                                 "game_id": g["game_id"], "pts_for": g["home_score"], "pts_against": g["away_score"],
                                 "club": g["home_team"]})
                if str(g.get("away_coach") or "") == hc_name:
                    rows.append({"season": g["season"], "week": g["week"], "gameday": g.get("gameday"),
                                 "game_id": g["game_id"], "pts_for": g["away_score"], "pts_against": g["home_score"],
                                 "club": g["away_team"]})
            career_pts = pd.DataFrame(rows)
        else:
            career_pts = pd.DataFrame()

        oc_stint = _window_games(tg, season, week, oc_since, None) if oc_since else season_g
        dc_stint = _window_games(tg, season, week, dc_since, None) if dc_since else season_g

        def pack_role(game_frames: dict, side: str, extra_labels: dict) -> dict:
            out = {}
            for key, gframe in game_frames.items():
                ids = set(gframe["game_id"].astype(str)) if gframe is not None and len(gframe) else set()
                plays = _plays_for(pbp, ids, club, side)
                # Career HC tendencies only from 2018+ pbp.
                labels = dict(extra_labels or {})
                if key == "all" and side in ("off", "def") and TENDENCY_FROM:
                    if gframe is not None and len(gframe) and "season" in gframe.columns:
                        early = int((gframe["season"] < TENDENCY_FROM).sum()) if "season" in gframe.columns else 0
                        if early:
                            labels["tendency_note"] = (
                                f"Play tendencies start in {TENDENCY_FROM}. "
                                f"{early} earlier games are in the points sample only."
                            )
                    if not pbp.empty:
                        plays = plays[plays["season"] >= TENDENCY_FROM] if "season" in plays.columns else plays
                score = _score_block(gframe)
                # For defense, swap the meaning of yds: already from defteam plays (yards allowed).
                block = _combine(score, _play_block(plays, side), labels)
                if key == "all" and extra_labels.get("stint_from"):
                    block["stint"] = f"{extra_labels['stint_from']}–{season}"
                out[key] = block
            return out

        hc_frames = {"season": season_g, "last3": last3_g, "all": career_pts if len(career_pts) else season_g}
        # Career plays should use career game ids, offense when club is the coach's team that day.
        # _plays_for uses a single club, so HC career offense/defense must be built across clubs.
        def hc_career_plays(side: str) -> pd.DataFrame:
            if career_pts is None or career_pts.empty or pbp.empty:
                return pbp.iloc[0:0].copy() if not pbp.empty else pd.DataFrame()
            parts = []
            for club_name, grp in career_pts.groupby("club"):
                parts.append(_plays_for(pbp, set(grp["game_id"].astype(str)), club_name, side))
            return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

        hc_off = {
            "season": _combine(_score_block(season_g), _play_block(_plays_for(pbp, set(season_g["game_id"].astype(str)) if len(season_g) else set(), club, "off"), "off")),
            "last3": _combine(_score_block(last3_g), _play_block(_plays_for(pbp, set(last3_g["game_id"].astype(str)) if len(last3_g) else set(), club, "off"), "off")),
            "all": _combine(
                _score_block(career_pts if len(career_pts) else season_g),
                _play_block(hc_career_plays("off"), "off"),
                {"tendency_from": TENDENCY_FROM, "points_from": 1999} if len(career_pts) else {},
            ),
        }
        hc_def = {
            "season": _combine(_score_block(season_g), _play_block(_plays_for(pbp, set(season_g["game_id"].astype(str)) if len(season_g) else set(), club, "def"), "def")),
            "last3": _combine(_score_block(last3_g), _play_block(_plays_for(pbp, set(last3_g["game_id"].astype(str)) if len(last3_g) else set(), club, "def"), "def")),
            "all": _combine(
                _score_block(career_pts if len(career_pts) else season_g),
                _play_block(hc_career_plays("def"), "def"),
                {"tendency_from": TENDENCY_FROM, "points_from": 1999} if len(career_pts) else {},
            ),
        }
        if len(career_pts) and (career_pts["season"] < TENDENCY_FROM).any():
            n_early = int((career_pts["season"] < TENDENCY_FROM).sum())
            note = f"Play tendencies start in {TENDENCY_FROM}. {n_early} earlier games count in points only."
            hc_off["all"]["tendency_note"] = note
            hc_def["all"]["tendency_note"] = note

        def coord_frames(stint_g, since, name, role):
            labels_all = {
                "stint_from": since,
                "sample": "current stint with this team only",
            }
            if since == season:
                labels_all["tenure_note"] = f"Hired for {season}; all-time is this season only."
            elif since and since > TENDENCY_FROM:
                pass
            elif since and since < TENDENCY_FROM:
                labels_all["tendency_note"] = f"Stint starts {since}, but play tendencies start in {TENDENCY_FROM}."
            if season not in coverage_years and role == "dc":
                labels_all["coverage_note"] = sources.get("coverage_gap")
            side = "off" if role == "oc" else "def"
            return {
                "season": _combine(_score_block(season_g), _play_block(_plays_for(pbp, set(season_g["game_id"].astype(str)) if len(season_g) else set(), club, side), side)),
                "last3": _combine(_score_block(last3_g), _play_block(_plays_for(pbp, set(last3_g["game_id"].astype(str)) if len(last3_g) else set(), club, side), side)),
                "all": _combine(_score_block(stint_g), _play_block(_plays_for(pbp, set(stint_g["game_id"].astype(str)) if len(stint_g) else set(), club, side), side), labels_all),
            }

        teams_out[club] = {
            "hc": {
                "name": hc_name,
                "source": "nflverse games" if recent is not None and not recent.empty else "staff table cross-check",
                "offense": hc_off,
                "defense": hc_def,
            },
            "oc": {
                "name": oc_name,
                "since": oc_since,
                "calls_plays": bool(info.get("oc_calls_plays")) and not info.get("hc_calls_offense"),
                "hc_calls_plays": bool(info.get("hc_calls_offense")),
                "source": "curated 2026 staff table",
                "stats": coord_frames(oc_stint, oc_since, oc_name, "oc"),
            },
            "dc": {
                "name": dc_name,
                "since": dc_since,
                "calls_plays": bool(info.get("dc_calls_plays")) or bool(info.get("hc_calls_defense")),
                "hc_calls_plays": bool(info.get("hc_calls_defense")),
                "source": "curated 2026 staff table",
                "stats": coord_frames(dc_stint, dc_since, dc_name, "dc"),
            },
            "note": info.get("note"),
        }

    # League baselines from this season sample (for the sim shrink).
    league = {}
    season_ids = set(games[(games["season"] == season) & (games["week"] < week)]["game_id"].astype(str))
    if not pbp.empty and season_ids:
        season_plays = pbp[pbp["game_id"].isin(season_ids)]
        drops = season_plays
        if "qb_dropback" in season_plays.columns:
            drops = season_plays[pd.to_numeric(season_plays["qb_dropback"], errors="coerce").fillna(0).eq(1)]
        if "n_blitzers" in drops.columns and len(drops):
            league["blitz"] = _rnd(_rate(pd.to_numeric(drops["n_blitzers"], errors="coerce").fillna(0).gt(0).astype(int)), 4)
        if "defense_man_zone_type" in drops.columns and len(drops):
            typ = drops["defense_man_zone_type"].dropna().astype(str).str.lower()
            labeled = typ.str.contains("man") | typ.str.contains("zone")
            if int(labeled.sum()):
                league["man"] = _rnd(float(typ.str.contains("man").sum()) / int(labeled.sum()), 4)

    return {
        "teams": teams_out,
        "league": league,
        "sources": sources,
        "missing": missing,
        "staff_sources": staff_doc.get("sources"),
        "staff_checked": staff_doc.get("checked"),
        "coverage_years": coverage_years,
        "tendency_from": TENDENCY_FROM,
    }


def apply(spec: dict, rates: dict) -> dict:
    """Stamp coaches onto engine sides. Never raises past this wrapper."""
    try:
        if not isinstance(spec, dict) or not rates:
            return {"stamped": 0}
        teams = rates.get("teams") or {}
        league = spec.setdefault("league", {})
        if rates.get("league"):
            if rates["league"].get("blitz") is not None:
                league.setdefault("dc_blitz", rates["league"]["blitz"])
            if rates["league"].get("man") is not None:
                league["dc_man"] = rates["league"]["man"]
        stamped = 0
        for key in ("away", "home"):
            side = spec.get(key)
            if not isinstance(side, dict):
                continue
            club = _club(side.get("team") or side.get("abbr"))
            blob = teams.get(club)
            if not blob:
                continue
            side["coaches"] = blob
            dc = (blob.get("dc") or {}).get("stats") or {}
            season = dc.get("season") or {}
            if season.get("blitz") is not None:
                side["dc_blitz_rate"] = season["blitz"]
                side["dc_blitz_n"] = season.get("blitz_n")
            # Only feed man/zone into the sim when this season's participation file loaded.
            if season.get("man") is not None and season.get("coverage_n") and not (rates.get("sources") or {}).get("coverage_gap"):
                side["dc_man_rate"] = season["man"]
                side["dc_man_n"] = season.get("coverage_n")
            stamped += 1
        return {"stamped": stamped}
    except Exception:
        return {"stamped": 0}


def stamp_payload(payload: dict, rates: dict | None) -> None:
    if not payload or not rates:
        return
    payload["v76"] = {
        "sources": rates.get("sources"),
        "staff_sources": rates.get("staff_sources"),
        "staff_checked": rates.get("staff_checked"),
        "missing": rates.get("missing"),
        "coverage_years": rates.get("coverage_years"),
        "tendency_from": rates.get("tendency_from"),
        "league": rates.get("league"),
    }
