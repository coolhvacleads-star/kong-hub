"""v72 layers: time to throw, red-zone/goal-line shares, last-3-week trends, line movement/CLV.

Individual offensive-line pressures allowed are not in any free nflverse/PFR
release for 2026 (advstats_week_ol_* returns 404). The sim keeps the team
pass-block pressure-allowed rate and labels the individual stat unavailable.

Sources are small or already in the publish cache: ngs_passing/receiving/rushing
(~0.6 / 1.0 / 0.3 MB), snap_counts_2026.csv.gz (~300 KB), and the current-season
pbp / stats_player_week files the pipeline already loads. No large new dumps.
The NFL.com NGS trends page is the same official Next Gen feed; we use the
nflverse extract and do not scrape nfl.com.
"""

from __future__ import annotations

import io
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

from hub.history import NFL_SOURCE
from hub.http_client import FetchResult, SourceBlocked, SourceFetchError, fetch
from hub.pressure_rates import person_key, team

BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
NGS_PASS = BASE + "nextgen_stats/ngs_passing.csv.gz"
NGS_REC = BASE + "nextgen_stats/ngs_receiving.csv.gz"
NGS_RUSH = BASE + "nextgen_stats/ngs_rushing.csv.gz"
SNAP_URL = BASE + "snap_counts/snap_counts_{year}.csv.gz"
STATS_URL = BASE + "player_stats/stats_player_week_{year}.parquet"
PBP_URL = BASE + "pbp/play_by_play_{year}.parquet"
LIVE_LINES = "https://coolhvacleads-star.github.io/kong-hub/data/line-history.json"
PBP_COLS = [
    "game_id", "season_type", "week", "posteam", "play_type", "yardline_100",
    "pass_attempt", "rush_attempt", "receiver_player_name", "rusher_player_name",
    "sack",
]
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetch_body(url: str, data_dir, timeout=180) -> bytes:
    return fetch(url, data_dir=data_dir, source=NFL_SOURCE, timeout=timeout).body


def _csv_gz(url: str, data_dir) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(_fetch_body(url, data_dir)), compression="gzip")


def _parquet(url: str, data_dir, columns=None) -> pd.DataFrame:
    return pd.read_parquet(io.BytesIO(_fetch_body(url, data_dir)), columns=columns)


def _local_fallback(url: str, data_dir) -> Path | None:
    name = url.rsplit("/", 1)[-1]
    roots = []
    if data_dir is not None:
        roots.extend([Path(data_dir), Path(data_dir) / "raw"])
    roots.append(Path("/workspace/kong-hub-pressure/raw"))
    for root in roots:
        path = root / name
        if path.exists() and path.stat().st_size > 1000:
            return path
    return None


def _load_csv_gz(url: str, data_dir) -> pd.DataFrame:
    path = _local_fallback(url, data_dir)
    if path is not None:
        return pd.read_csv(path, compression="gzip")
    return _csv_gz(url, data_dir)


def _load_parquet(url: str, data_dir, columns=None) -> pd.DataFrame:
    path = _local_fallback(url, data_dir)
    if path is not None:
        return pd.read_parquet(path, columns=columns)
    return _parquet(url, data_dir, columns=columns)


def _name_key(name) -> str | None:
    return person_key(name)


def build(season: int, week: int, data_dir=None) -> dict:
    """Assemble v72 player inputs for weeks before `week`."""
    missing: list[str] = []
    sources: dict[str, str] = {
        "ol_pressures": "unavailable: no free nflverse/PFR individual OL pressure-allowed file for 2026",
        "time_to_throw": "nflverse ngs_passing avg_time_to_throw",
        "ngs": "nflverse ngs_passing / ngs_receiving / ngs_rushing 2026 (same official NGS as nfl.com/stats/ngs/trends)",
        "red_zone": f"nflverse play_by_play_{season} yardline_100 <= 20 / <= 5, team share",
        "trends": f"stats_player_week + snap_counts last 3 weeks vs season, weeks 1-{week - 1}",
    }
    players: dict[str, dict] = defaultdict(dict)
    league: dict = {}

    _ngs(players, league, missing, season, week, data_dir)
    _red_zone(players, league, missing, season, week, data_dir)
    _trends(players, league, missing, season, week, data_dir)
    if league.get("ngs_files"):
        sources["ngs"] = league["ngs_files"]

    clean = {}
    for key, row in players.items():
        if not key:
            continue
        out = {k: (round(v, 5) if isinstance(v, float) else v) for k, v in row.items()}
        clean[key] = out
    return {
        "season": season,
        "week": week,
        "players": clean,
        "league": {k: (round(v, 5) if isinstance(v, float) else v) for k, v in league.items()},
        "sources": sources,
        "missing": missing,
        "ol_press_allow_individual": False,
        "ol_press_allow_note": sources["ol_pressures"],
    }



def _is_pct_col(col: str, sample) -> bool:
    """Aggressiveness, catch %, and 8+ box are 0-100 in NGS. CPOE is already in points."""
    if col in {"completion_percentage_above_expectation", "avg_time_to_throw", "avg_intended_air_yards",
               "avg_separation", "avg_cushion", "avg_yac_above_expectation",
               "rush_yards_over_expected_per_att", "efficiency"}:
        return False
    try:
        val = float(sample)
    except (TypeError, ValueError):
        return False
    return val > 1.5


def _to_rate(val, as_pct: bool):
    if val is None:
        return None
    v = float(val)
    return v / 100.0 if as_pct and abs(v) > 1.5 else v


def _weighted(grp, col, wcol):
    if col not in grp.columns:
        return None, 0
    series = pd.to_numeric(grp[col], errors="coerce")
    if wcol and wcol in grp.columns:
        weights = pd.to_numeric(grp[wcol], errors="coerce").fillna(0)
        mask = series.notna() & (weights > 0)
        if mask.any() and float(weights[mask].sum()) > 0:
            return float((series[mask] * weights[mask]).sum() / weights[mask].sum()), int(weights[mask].sum())
    series = series.dropna()
    if not len(series):
        return None, 0
    return float(series.mean()), int(len(series))


def _ngs(players, league, missing, season, week, data_dir) -> None:
    """Stamp official Next Gen Stats from the nflverse extracts (not an nfl.com scrape).

    Catch % over expected is not a column on ngs_receiving (no expected catch %).
    Catch percentage is stamped instead.
    """
    last3 = [w for w in range(max(1, week - 3), week)]
    packs = [
        ("ngs_passing", NGS_PASS, "attempts", [
            ("avg_time_to_throw", "time_to_throw", False, "time_to_throw"),
            ("aggressiveness", "ngs_aggr", True, "ngs_aggr"),
            ("completion_percentage_above_expectation", "ngs_cpoe", False, "ngs_cpoe"),
            ("avg_intended_air_yards", "ngs_air_yards", False, "ngs_air_yards"),
        ]),
        ("ngs_receiving", NGS_REC, "targets", [
            ("avg_separation", "ngs_sep", False, "ngs_sep"),
            ("avg_cushion", "ngs_cushion", False, "ngs_cushion"),
            ("avg_yac_above_expectation", "ngs_yac_oe", False, "ngs_yac_oe"),
            ("catch_percentage", "ngs_catch_pct", True, "ngs_catch_pct"),
        ]),
        ("ngs_rushing", NGS_RUSH, "rush_attempts", [
            ("rush_yards_over_expected_per_att", "ngs_ryoe", False, "ngs_ryoe"),
            ("efficiency", "ngs_rush_eff", False, "ngs_rush_eff"),
            ("percent_attempts_gte_eight_defenders", "ngs_box8", True, "ngs_box8"),
        ]),
    ]
    loaded = []
    for label, url, wcol, fields in packs:
        try:
            frame = _load_csv_gz(url, data_dir)
        except Exception as exc:
            missing.append(f"{label}: {type(exc).__name__}")
            continue
        need = [col for col, *_ in fields if col in frame.columns]
        if not need:
            missing.append(f"{label} missing expected NGS columns")
            continue
        if "season" not in frame.columns:
            missing.append(f"{label} has no season column")
            continue
        frame = frame[(frame.season == season) & (pd.to_numeric(frame.week, errors="coerce").fillna(-1) < week)].copy()
        if "season_type" in frame.columns:
            st = frame.season_type.astype(str).str.upper()
            weekn = pd.to_numeric(frame.week, errors="coerce").fillna(-1)
            frame = frame[(weekn == 0) | (st.isin(["REG", "REGULAR", "REGULAR SEASON"]))]
        if frame.empty:
            missing.append(f"{label} {season} has no weeks before {week}")
            continue
        name_col = "player_display_name" if "player_display_name" in frame.columns else "player_name"
        team_col = "team_abbr" if "team_abbr" in frame.columns else "team"
        weekn = pd.to_numeric(frame.week, errors="coerce").fillna(-1)
        weekly = frame[weekn > 0]
        for col, dest, as_pct, league_key in fields:
            if col not in frame.columns:
                if col == "catch_percentage":
                    continue
                missing.append(f"{label} missing {col}")
                continue
            series = pd.to_numeric(weekly[col] if len(weekly) else frame[col], errors="coerce")
            weights = None
            if wcol in (weekly if len(weekly) else frame).columns:
                weights = pd.to_numeric((weekly if len(weekly) else frame)[wcol], errors="coerce").fillna(0)
            use = series.dropna()
            if as_pct:
                # detect once
                as_pct = bool(len(use) and float(use.abs().median()) > 1.5)
            if weights is not None:
                mask = series.notna() & (weights > 0)
                if mask.any() and float(weights[mask].sum()) > 0:
                    league[league_key] = _to_rate(float((series[mask] * weights[mask]).sum() / weights[mask].sum()), as_pct)
                elif len(use):
                    league[league_key] = _to_rate(float(use.mean()), as_pct)
            elif len(use):
                league[league_key] = _to_rate(float(use.mean()), as_pct)

        def stamp_group(grp, club=None):
            name = grp[name_col].dropna().iloc[0] if name_col in grp.columns and grp[name_col].notna().any() else None
            pk = _name_key(name)
            if not pk:
                return
            week_g = pd.to_numeric(grp.week, errors="coerce").fillna(-1)
            szn = grp[week_g == 0]
            use = szn if len(szn) else grp[week_g > 0]
            rec = grp[week_g.isin(last3)]
            row = players[f"{pk}|{team(club)}"] if club else players[f"{pk}|*"]
            star = players[f"{pk}|*"]
            for col, dest, as_pct, _league_key in fields:
                if col not in grp.columns:
                    continue
                # re-detect as_pct from this group's season values
                sample = pd.to_numeric(use[col] if len(use) else grp[col], errors="coerce").dropna()
                pct = as_pct and bool(len(sample) and float(sample.abs().median()) > 1.5)
                val, n = _weighted(use if len(use) else grp, col, wcol)
                if val is not None:
                    row[dest] = _to_rate(val, pct)
                    row[dest + "_n"] = n
                    star.setdefault(dest, row[dest])
                    star.setdefault(dest + "_n", n)
                    if dest == "time_to_throw":
                        row["time_to_throw_source"] = "NGS avg_time_to_throw"
                        star.setdefault("time_to_throw_source", "NGS avg_time_to_throw")
                l3, n3 = _weighted(rec, col, wcol)
                if l3 is not None and n3:
                    row[dest + "_l3"] = _to_rate(l3, pct)
                    row[dest + "_l3_n"] = n3
                    star.setdefault(dest + "_l3", row[dest + "_l3"])

        if name_col in frame.columns:
            if team_col in frame.columns:
                for (club, _name), grp in frame.groupby([team_col, name_col], dropna=False):
                    stamp_group(grp, club)
            else:
                for _name, grp in frame.groupby(name_col, dropna=False):
                    stamp_group(grp)
        loaded.append(f"{label} weeks 0-{week - 1}" if week > 1 else label)
    if "ngs_catch_pct" in league and "ngs_catch_oe" not in league:
        missing.append("ngs_receiving has no catch % over expected column; stamped catch % instead (no nfl.com scrape)")
    league["ngs_files"] = ", ".join(loaded) or "failed"


def _red_zone(players, league, missing, season, week, data_dir) -> None:
    try:
        cols = list(PBP_COLS)
        pbp = _load_parquet(PBP_URL.format(year=season), data_dir, columns=None)
        have = [c for c in cols if c in pbp.columns]
        pbp = pbp[have].copy()
    except Exception as exc:
        missing.append(f"pbp red zone: {type(exc).__name__}")
        return
    if "week" not in pbp.columns or "yardline_100" not in pbp.columns:
        missing.append("pbp missing week or yardline_100")
        return
    if "season_type" in pbp.columns:
        pbp = pbp[pbp.season_type.astype(str).str.upper().isin(["REG", "REGULAR"])]
    pbp = pbp[pd.to_numeric(pbp.week, errors="coerce").fillna(99) < week].copy()
    pbp["yardline_100"] = pd.to_numeric(pbp.yardline_100, errors="coerce")
    pbp["posteam"] = pbp.posteam.map(team) if "posteam" in pbp.columns else ""

    def zone_shares(frame, tag):
        team_tgt = defaultdict(int)
        team_car = defaultdict(int)
        player_tgt = defaultdict(int)
        player_car = defaultdict(int)
        if "receiver_player_name" in frame.columns:
            passes = frame
            if "play_type" in frame.columns:
                passes = frame[frame.play_type.astype(str).eq("pass")]
            elif "pass_attempt" in frame.columns:
                passes = frame[pd.to_numeric(frame.pass_attempt, errors="coerce").fillna(0) == 1]
            for rec in passes.itertuples(index=False):
                name = getattr(rec, "receiver_player_name", None)
                club = getattr(rec, "posteam", None)
                if not isinstance(name, str) or not name.strip() or not club:
                    continue
                team_tgt[club] += 1
                player_tgt[(club, name.strip())] += 1
        if "rusher_player_name" in frame.columns:
            runs = frame
            if "play_type" in frame.columns:
                runs = frame[frame.play_type.astype(str).eq("run")]
            elif "rush_attempt" in frame.columns:
                runs = frame[pd.to_numeric(frame.rush_attempt, errors="coerce").fillna(0) == 1]
            for rec in runs.itertuples(index=False):
                name = getattr(rec, "rusher_player_name", None)
                club = getattr(rec, "posteam", None)
                if not isinstance(name, str) or not name.strip() or not club:
                    continue
                team_car[club] += 1
                player_car[(club, name.strip())] += 1
        for (club, name), n in player_tgt.items():
            pk = _name_key(name)
            if not pk or not team_tgt[club]:
                continue
            row = players[f"{pk}|{club}"]
            row[f"{tag}_tgt_share"] = n / team_tgt[club]
            row[f"{tag}_tgt"] = n
            row[f"{tag}_team_tgt"] = team_tgt[club]
            players[f"{pk}|*"].setdefault(f"{tag}_tgt_share", n / team_tgt[club])
        for (club, name), n in player_car.items():
            pk = _name_key(name)
            if not pk or not team_car[club]:
                continue
            row = players[f"{pk}|{club}"]
            row[f"{tag}_car_share"] = n / team_car[club]
            row[f"{tag}_car"] = n
            row[f"{tag}_team_car"] = team_car[club]
            players[f"{pk}|*"].setdefault(f"{tag}_car_share", n / team_car[club])
        return {"tgt": sum(team_tgt.values()), "car": sum(team_car.values())}

    rz = pbp[pbp.yardline_100 <= 20]
    gl = pbp[pbp.yardline_100 <= 5]
    league["rz"] = zone_shares(rz, "rz")
    league["gl"] = zone_shares(gl, "gl")


def _trends(players, league, missing, season, week, data_dir) -> None:
    last3 = list(range(max(1, week - 3), week))
    season_weeks = list(range(1, week))
    # Target and carry shares from stats_player_week (already a pipeline file).
    try:
        stats = _load_parquet(STATS_URL.format(year=season), data_dir)
        if "season_type" in stats.columns:
            stats = stats[stats.season_type.astype(str).str.upper().isin(["REG", "REGULAR"])]
        stats = stats[pd.to_numeric(stats.week, errors="coerce").fillna(99) < week].copy()
        stats["club"] = stats.team.map(team) if "team" in stats.columns else ""
        name_col = "player_display_name" if "player_display_name" in stats.columns else "player_name"
        for (club, name), grp in stats.groupby(["club", name_col], dropna=False):
            pk = _name_key(name)
            if not pk:
                continue
            def avg(frame, col):
                if col not in frame.columns or frame.empty:
                    return None
                series = pd.to_numeric(frame[col], errors="coerce").dropna()
                return float(series.mean()) if len(series) else None

            def share_car(frame):
                # carry share ≈ player carries / team carries in those weeks, computed later; weekly file has no share.
                if "carries" not in frame.columns:
                    return None
                return float(pd.to_numeric(frame.carries, errors="coerce").fillna(0).sum())

            szn = grp
            rec = grp[grp.week.isin(last3)]
            tgt_s = avg(szn, "target_share")
            tgt_3 = avg(rec, "target_share")
            row = players[f"{pk}|{club}"]
            if tgt_s is not None:
                row["tgt_share_szn"] = tgt_s
            if tgt_3 is not None:
                row["tgt_share_l3"] = tgt_3
            row["car_szn"] = share_car(szn)
            row["car_l3"] = share_car(rec)
            row["trend_games_l3"] = int(rec.week.nunique()) if "week" in rec.columns else 0
            star = players[f"{pk}|*"]
            for key in ("tgt_share_szn", "tgt_share_l3", "car_szn", "car_l3", "trend_games_l3"):
                if row.get(key) is not None:
                    star.setdefault(key, row[key])
        # Team carries for share
        if "carries" in stats.columns:
            team_szn = stats.groupby("club").carries.apply(lambda s: float(pd.to_numeric(s, errors="coerce").fillna(0).sum()))
            team_l3 = stats[stats.week.isin(last3)].groupby("club").carries.apply(lambda s: float(pd.to_numeric(s, errors="coerce").fillna(0).sum()))
            for key, row in list(players.items()):
                if "|*" in key or row.get("car_szn") is None:
                    continue
                club = key.split("|", 1)[-1]
                tot_s, tot_3 = team_szn.get(club), team_l3.get(club)
                if tot_s:
                    row["car_share_szn"] = row["car_szn"] / tot_s
                if tot_3:
                    row["car_share_l3"] = row["car_l3"] / tot_3
    except Exception as exc:
        missing.append(f"stats_player_week trends: {type(exc).__name__}")

    # Snap % from snap_counts (small csv).
    try:
        snaps = _load_csv_gz(SNAP_URL.format(year=season), data_dir)
        if "week" not in snaps.columns:
            raise ValueError("no week")
        snaps = snaps[pd.to_numeric(snaps.week, errors="coerce").fillna(99) < week].copy()
        name_col = "player" if "player" in snaps.columns else "player_name"
        team_col = "team" if "team" in snaps.columns else "club"
        pct_col = "offense_pct" if "offense_pct" in snaps.columns else None
        if pct_col is None and "offense_snaps" in snaps.columns and "offense_pct" not in snaps.columns:
            # leave share from snaps / team later; some files only have snap counts
            pct_col = None
        snaps["club"] = snaps[team_col].map(team)
        snaps["week"] = pd.to_numeric(snaps.week, errors="coerce")

        def mean_pct(frame):
            if pct_col is None or frame.empty:
                return None
            series = pd.to_numeric(frame[pct_col], errors="coerce").dropna()
            if not len(series):
                return None
            val = float(series.mean())
            return val / 100.0 if val > 1.5 else val

        for (club, name), grp in snaps.groupby(["club", name_col], dropna=False):
            pk = _name_key(name)
            if not pk:
                continue
            rec = grp[grp.week.isin(last3)]
            row = players[f"{pk}|{club}"]
            szn_pct, l3_pct = mean_pct(grp), mean_pct(rec)
            if szn_pct is not None:
                row["snap_pct_szn"] = szn_pct
            if l3_pct is not None:
                row["snap_pct_l3"] = l3_pct
            players[f"{pk}|*"].setdefault("snap_pct_szn", szn_pct)
            if l3_pct is not None:
                players[f"{pk}|*"].setdefault("snap_pct_l3", l3_pct)
    except Exception as exc:
        missing.append(f"snap_counts: {type(exc).__name__}")

    # Route participation is not in stats_player_week, and 2026 pbp_participation has been 404.
    # If a cached participation or route file appears, fill route_pct_l3; otherwise mark it.
    try:
        part_url = BASE + f"pbp_participation/pbp_participation_{season}.parquet"
        path = _local_fallback(part_url, data_dir)
        if path is None:
            raise FileNotFoundError("no local participation and skip a 404 download")
        # Don't fetch if not cached; participation was previously 404 and is large.
        missing.append("route participation last-3: 2026 pbp_participation not on disk; not downloaded")
    except FileNotFoundError:
        missing.append("route participation last-3: unavailable (no 2026 participation file)")
    except Exception as exc:
        missing.append(f"route participation: {type(exc).__name__}")


def _lookup(rates: dict, name, club=None) -> dict:
    pk = _name_key(name)
    if not pk:
        return {}
    players = rates.get("players") or {}
    out = dict(players.get(f"{pk}|*") or {})
    if club:
        out.update(players.get(f"{pk}|{team(club)}") or {})
    return out


def apply(spec: dict, rates: dict) -> dict:
    """Stamp v72 fields onto engine players. Never raises past this wrapper."""
    try:
        if not isinstance(spec, dict) or not rates:
            return {"stamped": 0}
        league = spec.setdefault("league", {})
        if rates.get("league"):
            keep = {
                "time_to_throw", "ngs_aggr", "ngs_cpoe", "ngs_air_yards",
                "ngs_sep", "ngs_cushion", "ngs_yac_oe", "ngs_catch_pct",
                "ngs_ryoe", "ngs_rush_eff", "ngs_box8",
            }
            league.update({k: v for k, v in rates["league"].items() if k in keep})
        league["ol_press_allow_individual"] = False
        league["ol_press_allow_note"] = rates.get("ol_press_allow_note")
        stamped = 0
        for key in ("away", "home"):
            side = spec.get(key)
            if not isinstance(side, dict):
                continue
            club = team(side.get("team"))
            ol = side.setdefault("unit_ol", {})
            if isinstance(ol, dict):
                ol["press_allow_individual"] = False
                ol["press_allow_note"] = rates.get("ol_press_allow_note")
            for player in side.get("players") or []:
                if not isinstance(player, dict):
                    continue
                entry = _lookup(rates, player.get("name"), club)
                if not entry:
                    continue
                for field, value in entry.items():
                    if value is not None and field not in {"car_szn", "car_l3"}:
                        player[field] = value
                # Trend arrows vs season.
                trend = {}
                for metric, l3, szn, thresh, invert in (
                    ("snap", "snap_pct_l3", "snap_pct_szn", 0.03, False),
                    ("route", "route_pct_l3", "route_pct_szn", 0.03, False),
                    ("tgt", "tgt_share_l3", "tgt_share_szn", 0.03, False),
                    ("car", "car_share_l3", "car_share_szn", 0.03, False),
                    ("ttt", "time_to_throw_l3", "time_to_throw", 0.10, True),
                    ("aggr", "ngs_aggr_l3", "ngs_aggr", 0.03, False),
                    ("cpoe", "ngs_cpoe_l3", "ngs_cpoe", 1.0, False),
                    ("air", "ngs_air_yards_l3", "ngs_air_yards", 0.80, False),
                    ("sep", "ngs_sep_l3", "ngs_sep", 0.20, False),
                    ("cushion", "ngs_cushion_l3", "ngs_cushion", 0.40, False),
                    ("yac", "ngs_yac_oe_l3", "ngs_yac_oe", 0.40, False),
                    ("catch", "ngs_catch_pct_l3", "ngs_catch_pct", 0.05, False),
                    ("ryoe", "ngs_ryoe_l3", "ngs_ryoe", 0.30, False),
                    ("eff", "ngs_rush_eff_l3", "ngs_rush_eff", 0.30, True),
                    ("box8", "ngs_box8_l3", "ngs_box8", 0.05, False),
                ):
                    a, b = entry.get(l3), entry.get(szn)
                    if a is None or b is None:
                        continue
                    delta = a - b
                    if invert:
                        direction = "up" if delta <= -thresh else ("down" if delta >= thresh else "flat")
                    else:
                        direction = "up" if delta >= thresh else ("down" if delta <= -thresh else "flat")
                    trend[metric] = {
                        "l3": round(a, 4),
                        "szn": round(b, 4),
                        "delta": round(delta, 4),
                        "dir": direction,
                    }
                if entry.get("trend_games_l3") is not None:
                    trend["games"] = entry["trend_games_l3"]
                if trend:
                    player["trend"] = trend
                stamped += 1
        return {"stamped": stamped}
    except Exception:
        return {"stamped": 0}


def _parse_iso(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def load_line_history(folder: Path) -> dict:
    path = Path(folder) / "line-history.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    try:
        req = Request(LIVE_LINES, headers={"User-Agent": "KongHub/1.0 (line-history; analysis only)", "Accept": "application/json"})
        with urlopen(req, timeout=20) as res:
            if res.status == 200:
                return json.loads(res.read().decode("utf-8"))
    except Exception:
        pass
    return {"props": {}, "clv": []}


def stamp_lines(payload: dict, folder: Path, now: str | None = None) -> dict:
    """Merge opening vs current DK/FD lines, freeze closes after kickoff, annotate the board."""
    now = now or _utc()
    moment = _parse_iso(now) or datetime.now(timezone.utc)
    prior = load_line_history(folder)
    props = dict(prior.get("props") or {})
    clv_log = list(prior.get("clv") or [])
    games = {g.get("id"): g for g in (payload.get("games") or []) if isinstance(g, dict)}

    def kicked(game) -> bool:
        if not game:
            return False
        if game.get("completed") or game.get("status") in {"final", "in", "inprogress"}:
            return True
        tip = _parse_iso(game.get("kickoff"))
        return bool(tip and moment >= tip)

    seen_clv = {(row.get("key"), row.get("book")) for row in clv_log}
    for player in payload.get("players") or []:
        if not isinstance(player, dict):
            continue
        name = player.get("name")
        game = games.get(player.get("game") or player.get("gameId") or player.get("game_id"))
        started = kicked(game)
        for stat, block in (player.get("stats") or {}).items():
            if not isinstance(block, dict):
                continue
            side = block.get("board_side") or ("over" if stat != "anytime_td" else "yes")
            pick_line = block.get("line")
            for book, offer in (block.get("books") or {}).items():
                if not isinstance(offer, dict) or offer.get("line") is None:
                    continue
                key = f"{name}|{stat}|{book}|{payload.get('week')}"
                current = float(offer["line"])
                rec = props.get(key) or {}
                if rec.get("open") is None:
                    rec = {
                        "player": name,
                        "stat": stat,
                        "book": book,
                        "open": current,
                        "open_at": now,
                        "current": current,
                        "current_at": now,
                        "close": rec.get("close"),
                        "close_at": rec.get("close_at"),
                        "history": rec.get("history") or [],
                    }
                rec["current"] = current
                rec["current_at"] = now
                hist = list(rec.get("history") or [])
                if not hist or hist[-1].get("line") != current:
                    hist.append({"t": now, "line": current})
                rec["history"] = hist[-20:]
                if started and rec.get("close") is None:
                    rec["close"] = current
                    rec["close_at"] = now
                props[key] = rec
                move = None if rec.get("open") is None else round(current - float(rec["open"]), 2)
                offer["open"] = rec.get("open")
                offer["move"] = move
                offer["close"] = rec.get("close")
                if rec.get("close") is not None and pick_line is not None and side:
                    close = float(rec["close"])
                    picked = float(pick_line)
                    sign = -1 if str(side).lower() in {"under", "u"} else 1
                    offer["clv"] = round((close - picked) * sign, 2)
                    clv_key = (key, book)
                    if clv_key not in seen_clv:
                        clv_log.append({
                            "key": key,
                            "player": name,
                            "stat": stat,
                            "book": book,
                            "pick_line": picked,
                            "side": side,
                            "close": close,
                            "clv": offer["clv"],
                            "kickoff": (game or {}).get("kickoff"),
                            "logged_at": now,
                        })
                        seen_clv.add(clv_key)
                block.setdefault("open", rec.get("open"))
                block.setdefault("move", move)

    # Drop stale weeks older than 2.
    week = int(payload.get("week") or 0)
    if week:
        props = {k: v for k, v in props.items() if k.endswith(f"|{week}") or k.endswith(f"|{week - 1}")}
    out = {
        "season": payload.get("season"),
        "week": payload.get("week"),
        "updated_at": now,
        "props": props,
        "clv": clv_log[-400:],
        "source": "Kong DK/FD prop sync history; opening is the first line seen this week",
    }
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "line-history.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    return {"props": len(props), "clv": len(out["clv"])}
