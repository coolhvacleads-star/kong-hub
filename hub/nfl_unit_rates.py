"""Weekly unit efficiency for the sim, from free nflverse releases.

Sources (weeks before the target week only):
- PFR advanced defense (pfr_advstats): pressures, sacks, QB hits, hurries,
  blitzes (def_times_blitzed), coverage (targets, yards/target, passer rating
  allowed, TDs allowed).
- nflverse stats_player_week: tackles for loss (for splash), passing / rushing
  / receiving EPA, CPOE, sacks suffered.
- nflverse play_by_play: EPA/play, success rate, CPOE, EPA/target.
- Team dropbacks from play_by_play, used for rates and LB blitz percentage.

OL individual pressures / sacks allowed are not in the nflverse PFR files, so
tackle / guard / center units fall back to the team pass-block rates, then
split only by which starters are active. Edge side comes from ESPN depth-chart
slots (LDE, RDE, LOLB, ROLB) or engine labels (LEDG / REDG); unknown sides use
the edge-vs-tackles average. Players flip; this is primary side only.

Every rate is shrunk toward the league average. A missing source is skipped.
"""

from __future__ import annotations

import io
import json
import math
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import pandas as pd

BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
URLS = {
    "pbp": BASE + "pbp/play_by_play_{year}.parquet",
    "pfr_def": BASE + "pfr_advstats/advstats_week_def_{year}.parquet",
    "pfr_pass": BASE + "pfr_advstats/advstats_week_pass_{year}.parquet",
    "stats": BASE + "stats_player/stats_player_week_{year}.parquet",
}
PBP_COLS = [
    "game_id", "week", "season_type", "posteam", "defteam", "qb_dropback",
    "pass_attempt", "complete_pass", "sack", "epa", "success", "cpoe",
    "passer_player_name", "receiver_player_name", "rusher_player_name",
    "play_type",
]
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
ALIAS = {"LA": "LAR", "STL": "LAR", "SD": "LAC", "OAK": "LV", "JAC": "JAX", "WSH": "WAS"}
LEFT_EDGE = {"LEDG", "LDE", "LOLB", "LE", "LDE/LOLB", "WLB"}
RIGHT_EDGE = {"REDG", "RDE", "ROLB", "RE", "RDE/ROLB", "SLB"}
EDGE_POS = LEFT_EDGE | RIGHT_EDGE | {"EDGE", "DE", "OLB"}
INT_POS = {"DT", "NT", "IDL", "LDT", "RDT", "DI", "NG"}
LB_POS = {"LB", "ILB", "OLB", "MLB", "WILL", "MIKE", "SAM", "WLB", "SLB", "LOLB", "ROLB"}
S_POS = {"S", "SS", "FS", "SAF", "SAFETY"}
CB_POS = {"CB", "DB", "NB", "NCB"}
LT_POS = {"LT"}
RT_POS = {"RT"}
T_POS = {"LT", "RT", "OT", "T"}
G_POS = {"LG", "RG", "G", "OG", "IOL"}
C_POS = {"C"}
UNIT_CAP = 0.12
BLITZ_CAP = 0.06
LAST_GOOD_NAME = "unit-rates-last.json"


def team(code) -> str:
    text = str(code or "").upper()
    return ALIAS.get(text, text)


def name_key(name) -> str:
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", text)
    return re.sub(r"\s+", " ", text).strip()


def person_key(name) -> str | None:
    text = str(name or "").replace(".", " ").replace("'", "").replace("’", "")
    parts = [part for part in text.split() if part and part.lower() not in SUFFIXES]
    if len(parts) < 2:
        return None
    return f"{parts[0][0].lower()}|{parts[-1].lower()}"


def _shrink(value, n, league, prior):
    if value is None or league is None:
        return league
    try:
        size = float(n or 0)
    except (TypeError, ValueError):
        size = 0.0
    w = size / (size + prior) if size > 0 else 0.0
    return w * float(value) + (1.0 - w) * float(league)


def _num(value):
    try:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _clamp(value, lo, hi):
    return lo if value < lo else hi if value > hi else value


def _is_out(player: dict) -> bool:
    status = str((player or {}).get("status") or "").lower()
    return bool((player or {}).get("out")) or status in {"out", "ir", "doubtful", "inactive", "suspended"} or "reserve" in status


def _default_loader(data_dir):
    def load(kind: str, year: int, columns=None):
        url = URLS[kind].format(year=year)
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
        kwargs = {} if columns is None else {"columns": [c for c in columns if True]}
        try:
            return pd.read_parquet(io.BytesIO(body), **kwargs)
        except Exception:
            return pd.read_parquet(io.BytesIO(body))
    return load


def _reg_week(frame: pd.DataFrame, week: int) -> pd.DataFrame:
    work = frame
    if "game_type" in work.columns:
        work = work[work.game_type.astype(str).str.upper().isin(["REG", "REGULAR"])]
    if "season_type" in work.columns:
        work = work[work.season_type.astype(str).str.upper().eq("REG")]
    if "week" in work.columns:
        work = work[pd.to_numeric(work.week, errors="coerce") < week]
    return work


def last_good_path(data_dir) -> Path:
    root = Path(data_dir) if data_dir else Path(".")
    return root / LAST_GOOD_NAME


def save_last_good(data_dir, rates: dict) -> None:
    try:
        path = last_good_path(data_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        slim = {k: rates[k] for k in ("season", "week", "players", "teams", "league", "sources", "missing", "edge_sides") if k in rates}
        path.write_text(json.dumps(slim))
    except Exception:
        pass


def load_last_good(data_dir) -> dict | None:
    try:
        path = last_good_path(data_dir)
        if not path.exists():
            return None
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or not data.get("players"):
            return None
        data["fallback"] = True
        return data
    except Exception:
        return None


def edge_sides_from_conn(conn) -> dict:
    """Primary edge side from the latest ESPN (or any) depth chart: LDE/LOLB -> L, RDE/ROLB -> R."""
    out: dict[str, str] = {}
    try:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='depth_charts'").fetchone() is None:
            return out
        rows = conn.execute(
            """
            SELECT player_name, team, position, as_of
              FROM depth_charts
             WHERE sport='nfl' AND position IS NOT NULL
             ORDER BY as_of DESC
            """
        )
        seen = set()
        for row in rows:
            key = (name_key(row["player_name"]), team(row["team"]))
            if not key[0] or key in seen:
                continue
            seen.add(key)
            side = _side_from_pos(row["position"])
            if side:
                out[f"{key[0]}|{key[1]}"] = side
                out.setdefault(key[0], side)
    except Exception:
        return out
    return out


def _side_from_pos(pos) -> str | None:
    text = str(pos or "").upper().replace("-", "").replace(" ", "")
    if text in LEFT_EDGE or text in {"LDE", "LOLB", "LE", "LEDG"}:
        return "L"
    if text in RIGHT_EDGE or text in {"RDE", "ROLB", "RE", "REDG"}:
        return "R"
    return None


def _slot_from_pos(pos) -> str | None:
    text = str(pos or "").upper().replace("-", "").replace(" ", "")
    if text in {"LT"}:
        return "LT"
    if text in {"RT"}:
        return "RT"
    if text in {"LG"}:
        return "LG"
    if text in {"RG"}:
        return "RG"
    if text in {"C"}:
        return "C"
    if text in {"OT", "T"}:
        return "T"
    if text in {"G", "OG", "IOL"}:
        return "G"
    return None


def build(season: int, week: int, data_dir=None, loader=None, edge_sides: dict | None = None) -> dict:
    load = loader or _default_loader(data_dir)
    missing: list[str] = []
    sources: dict[str, str] = {}
    store: dict[str, dict] = {}
    look: dict[str, dict] = {}
    teams: dict[str, dict] = defaultdict(lambda: {"games": 0, "dropbacks": 0, "sacks_allowed": 0.0, "press_allowed": 0.0})
    dropbacks = pd.DataFrame()

    def slot(name, club=None) -> dict:
        pk = person_key(name)
        nk = name_key(name)
        club_t = team(club) if club else None
        keys = []
        if pk and club_t:
            keys.append(f"{pk}|{club_t}")
        if nk and club_t:
            keys.append(f"{nk}|{club_t}")
        if pk:
            keys.append(pk)
        if nk:
            keys.append(nk)
        for cand in keys:
            row = look.get(cand)
            if row is not None:
                if name and len(str(name)) > len(str(row.get("name") or "")):
                    row["name"] = name
                if club_t and not row.get("team"):
                    row["team"] = club_t
                return row
        if not (pk or nk):
            return {}
        canon = keys[0]
        row = {"name": name, "team": club_t, "key": nk, "pkey": pk, "games": set()}
        store[canon] = row
        for cand in keys:
            look.setdefault(cand, row)
        return row

    # Play-by-play: dropbacks, EPA, success, CPOE, EPA/target.
    try:
        pbp = _reg_week(load("pbp", season, PBP_COLS), week)
        pbp["offense"] = pbp.posteam.map(team)
        pbp["defense"] = pbp.defteam.map(team)
        drops = pbp[pbp.qb_dropback == 1]
        dropbacks = drops.groupby(["defense", "week", "game_id"], as_index=False).size().rename(columns={"size": "dropbacks"})
        team_drops = drops.groupby("defense")["game_id"].nunique().to_dict()
        team_db = drops.groupby("defense").size().to_dict()
        off_sacks = pbp[pbp.sack == 1].groupby("offense").size().to_dict()
        off_db = drops.groupby("offense").size().to_dict()
        off_games = pbp.groupby("offense")["game_id"].nunique().to_dict()
        for club, n in team_db.items():
            teams[club]["dropbacks"] = int(n)
            teams[club]["games"] = int(team_drops.get(club) or 0)
        for club, n in off_db.items():
            teams[club]["off_dropbacks"] = int(n)
            teams[club]["sacks_allowed"] = float(off_sacks.get(club) or 0)
            teams[club]["off_games"] = int(off_games.get(club) or 0)
        # QB EPA / success / CPOE
        qb = drops[drops.passer_player_name.notna()]
        for (club, name), grp in qb.groupby(["offense", "passer_player_name"]):
            row = slot(name, club)
            row["qb_n"] = int(len(grp))
            row["qb_epa"] = _num(grp.epa.mean())
            row["qb_sr"] = _num(grp.success.mean()) if "success" in grp else None
            cpoe = grp.cpoe.dropna() if "cpoe" in grp else pd.Series(dtype=float)
            row["qb_cpoe"] = _num(cpoe.mean()) if len(cpoe) else None
            row["games"].update(grp.game_id.dropna().tolist())
        # WR/TE/RB receiving EPA/target + success
        tgt = pbp[(pbp.pass_attempt == 1) & (pbp.sack != 1) & pbp.receiver_player_name.notna()]
        for (club, name), grp in tgt.groupby(["offense", "receiver_player_name"]):
            row = slot(name, club)
            row["tgt_n"] = int(len(grp))
            row["tgt_epa"] = _num(grp.epa.mean())
            row["tgt_sr"] = _num(grp.success.mean()) if "success" in grp else None
            row["games"].update(grp.game_id.dropna().tolist())
        # RB rush EPA + success
        rush = pbp[(pbp.play_type.astype(str) == "run") & pbp.rusher_player_name.notna()]
        for (club, name), grp in rush.groupby(["offense", "rusher_player_name"]):
            row = slot(name, club)
            row["rush_n"] = int(len(grp))
            row["rush_epa"] = _num(grp.epa.mean())
            row["rush_sr"] = _num(grp.success.mean()) if "success" in grp else None
            row["games"].update(grp.game_id.dropna().tolist())
        weeks = sorted({int(w) for w in pbp.week.dropna().tolist()}) if "week" in pbp else []
        sources["pbp"] = f"ok weeks {weeks[0]}-{weeks[-1]}" if weeks else "ok"
    except Exception as exc:
        missing.append(f"pbp ({type(exc).__name__}: {str(exc)[:160]})")
        sources["pbp"] = "failed"

    # PFR advanced defense: pass rush, coverage, blitzes.
    try:
        pfr = _reg_week(load("pfr_def", season), week)
        pfr["club"] = pfr.team.map(team)
        name_col = "pfr_player_name" if "pfr_player_name" in pfr.columns else "player"
        # dropbacks faced per defense-game, for blitz rate
        db_map = {}
        if len(dropbacks):
            for rec in dropbacks.itertuples(index=False):
                db_map[(rec.defense, int(rec.week), str(rec.game_id))] = int(rec.dropbacks)
        # also by team-week if game_id does not join
        db_week = {}
        if len(dropbacks):
            for rec in dropbacks.itertuples(index=False):
                db_week.setdefault((rec.defense, int(rec.week)), 0)
                db_week[(rec.defense, int(rec.week))] += int(rec.dropbacks)
        for rec in pfr.itertuples(index=False):
            name = getattr(rec, name_col, None)
            club = team(getattr(rec, "club", None) or getattr(rec, "team", None))
            row = slot(name, club)
            if not row:
                continue
            week_n = int(getattr(rec, "week", 0) or 0)
            game_id = str(getattr(rec, "game_id", "") or "")
            row.setdefault("press", 0.0)
            row.setdefault("sacks", 0.0)
            row.setdefault("hits", 0.0)
            row.setdefault("hurries", 0.0)
            row.setdefault("blitzes", 0.0)
            row.setdefault("comb", 0.0)
            row.setdefault("cov_tgt", 0.0)
            row.setdefault("cov_yds", 0.0)
            row.setdefault("cov_td", 0.0)
            row.setdefault("cov_comp", 0.0)
            row.setdefault("rating_w", 0.0)
            row.setdefault("rating_n", 0.0)
            row.setdefault("blitz_db", 0.0)
            row["press"] += _num(getattr(rec, "def_pressures", None)) or 0.0
            row["sacks"] += _num(getattr(rec, "def_sacks", None)) or 0.0
            row["hits"] += _num(getattr(rec, "def_times_hitqb", None)) or 0.0
            row["hurries"] += _num(getattr(rec, "def_times_hurried", None)) or 0.0
            row["comb"] += _num(getattr(rec, "def_tackles_combined", None)) or 0.0
            blitz = _num(getattr(rec, "def_times_blitzed", None)) or 0.0
            row["blitzes"] += blitz
            row["cov_tgt"] += _num(getattr(rec, "def_targets", None)) or 0.0
            row["cov_yds"] += _num(getattr(rec, "def_yards_allowed", None)) or 0.0
            row["cov_td"] += _num(getattr(rec, "def_receiving_td_allowed", None)) or 0.0
            row["cov_comp"] += _num(getattr(rec, "def_completions_allowed", None)) or 0.0
            rating = _num(getattr(rec, "def_passer_rating_allowed", None))
            tgt = _num(getattr(rec, "def_targets", None)) or 0.0
            if rating is not None and tgt > 0:
                row["rating_w"] += rating * tgt
                row["rating_n"] += tgt
            db = db_map.get((club, week_n, game_id))
            if db is None:
                db = db_week.get((club, week_n))
            if db:
                row["blitz_db"] += db
            row.setdefault("pfr_games", 0)
            row["pfr_games"] += 1
            if game_id:
                row["games"].add(game_id)
            elif week_n:
                row["games"].add(f"{club}-{week_n}")
        weeks = sorted({int(w) for w in pfr.week.dropna().tolist()}) if "week" in pfr else []
        sources["pfr_def"] = f"ok weeks {weeks[0]}-{weeks[-1]}" if weeks else "ok"
        if "def_times_blitzed" not in pfr.columns:
            missing.append("pfr_def missing def_times_blitzed (LB blitz skipped)")
            sources["lb_blitz"] = "missing"
        else:
            sources["lb_blitz"] = "ok"
    except Exception as exc:
        missing.append(f"pfr_def ({type(exc).__name__}: {str(exc)[:160]})")
        sources["pfr_def"] = "failed"
        sources.setdefault("lb_blitz", "failed")

    # TFL + EPA backups + sacks suffered (QB / team OL).
    try:
        stats = _reg_week(load("stats", season), week)
        name_col = "player_display_name" if "player_display_name" in stats.columns else "player_name"
        stats["club"] = (stats["team"] if "team" in stats.columns else stats["recent_team"]).map(team)
        for rec in stats.itertuples(index=False):
            name = getattr(rec, name_col, None)
            club = team(getattr(rec, "club", None))
            row = slot(name, club)
            if not row:
                continue
            tfl = _num(getattr(rec, "def_tackles_for_loss", None)) or 0.0
            row.setdefault("tfl", 0.0)
            row["tfl"] += tfl
            if row.get("qb_epa") is None:
                row["qb_epa"] = _num(getattr(rec, "passing_epa", None)) or row.get("qb_epa")
            if row.get("qb_cpoe") is None:
                row["qb_cpoe"] = _num(getattr(rec, "passing_cpoe", None)) or row.get("qb_cpoe")
            if row.get("rush_epa") is None:
                row["rush_epa"] = _num(getattr(rec, "rushing_epa", None)) or row.get("rush_epa")
            if row.get("tgt_epa") is None:
                row["tgt_epa"] = _num(getattr(rec, "receiving_epa", None)) or row.get("tgt_epa")
            sacks_s = _num(getattr(rec, "sacks_suffered", None))
            press = None
            if sacks_s:
                row.setdefault("sacks_suffered", 0.0)
                row["sacks_suffered"] += sacks_s
            if getattr(rec, "position", None):
                row.setdefault("stat_pos", str(rec.position).upper())
        weeks = sorted({int(w) for w in stats.week.dropna().tolist()}) if "week" in stats else []
        sources["stats_player"] = f"ok weeks {weeks[0]}-{weeks[-1]}" if weeks else "ok"
    except Exception as exc:
        missing.append(f"stats_player ({type(exc).__name__}: {str(exc)[:160]})")
        sources["stats_player"] = "failed"

    # PFR passing: pressures allowed and QB press-to-sack.
    try:
        passing = _reg_week(load("pfr_pass", season), week)
        passing["club"] = passing.team.map(team)
        name_col = "pfr_player_name" if "pfr_player_name" in passing.columns else "player"
        press_col = next((c for c in ("times_pressured", "pressures", "times_pressured_face") if c in passing.columns), None)
        sack_col = next((c for c in ("sack", "sacks", "times_sacked") if c in passing.columns), None)
        if press_col:
            for club, grp in passing.groupby("club"):
                teams[club]["press_allowed"] = float(pd.to_numeric(grp[press_col], errors="coerce").fillna(0).sum())
        for rec in passing.itertuples(index=False):
            name = getattr(rec, name_col, None)
            club = team(getattr(rec, "club", None) or getattr(rec, "team", None))
            row = slot(name, club)
            if not row:
                continue
            if press_col:
                row.setdefault("qb_press_faced", 0.0)
                row["qb_press_faced"] += _num(getattr(rec, press_col, None)) or 0.0
            if sack_col:
                row.setdefault("qb_sacks_faced", 0.0)
                row["qb_sacks_faced"] += _num(getattr(rec, sack_col, None)) or 0.0
        weeks = sorted({int(w) for w in passing.week.dropna().tolist()}) if "week" in passing else []
        sources["pfr_pass"] = f"ok weeks {weeks[0]}-{weeks[-1]}" if weeks else "ok"
    except Exception as exc:
        missing.append(f"pfr_pass ({type(exc).__name__}: {str(exc)[:160]})")
        sources["pfr_pass"] = "failed"

    # Finalize per-player rates and league baselines.
    for row in store.values():
        games = row.get("pfr_games") or len(row.get("games") or []) or 0
        row["g"] = int(games)
        row.pop("games", None)
        splash = (row.get("sacks") or 0) + (row.get("hits") or 0) + (row.get("tfl") or 0)
        row["splash"] = splash
        # Only stamp pass-rush / blitz rates on players who actually appeared in PFR defense.
        if row.get("pfr_games"):
            if games > 0:
                row["press_pg"] = (row.get("press") or 0) / games
                row["splash_pg"] = splash / games
                row["blitz_pg"] = (row.get("blitzes") or 0) / games
            if row.get("blitz_db"):
                row["blitz_rate"] = (row.get("blitzes") or 0) / row["blitz_db"]
                # pfr_def 2026 has no individual pass-rush snaps, so this is
                # pressures / team dropbacks faced, not per rush snap.
                row["press_rate"] = (row.get("press") or 0) / row["blitz_db"]
                row["press_db"] = row["blitz_db"]
                row["hurry_rate"] = (row.get("hurries") or 0) / row["blitz_db"]
                row["hit_rate"] = (row.get("hits") or 0) / row["blitz_db"]
            if games > 0:
                row["hurries_pg"] = (row.get("hurries") or 0) / games
                row["hits_pg"] = (row.get("hits") or 0) / games
                row["comb_pg"] = (row.get("comb") or 0) / games
        if row.get("cov_tgt"):
            row["cov_ypt"] = (row.get("cov_yds") or 0) / row["cov_tgt"]
            row["cov_cmp"] = (row.get("cov_comp") or 0) / row["cov_tgt"]
            if row.get("rating_n"):
                row["cov_rating"] = row["rating_w"] / row["rating_n"]
        if row.get("press"):
            row["press_to_sack"] = (row.get("sacks") or 0) / row["press"]
        if row.get("qb_press_faced"):
            row["qb_press_to_sack"] = (row.get("qb_sacks_faced") or 0) / row["qb_press_faced"]

    def avg(field, min_n=1, nfield="g", require=None):
        vals = []
        for row in store.values():
            if row.get(field) is None or (row.get(nfield) or row.get("g") or 0) < min_n:
                continue
            if require and not require(row):
                continue
            vals.append(row[field])
        return sum(vals) / len(vals) if vals else None

    def is_rusher(row):
        pos = str(row.get("stat_pos") or "").upper()
        return pos in EDGE_POS | INT_POS | LB_POS or (row.get("press") or 0) + (row.get("splash") or 0) >= 8

    def is_lb(row):
        pos = str(row.get("stat_pos") or "").upper()
        return pos in (LB_POS - {"LOLB", "ROLB"} | {"LB", "ILB", "MLB", "WILL", "MIKE", "SAM"}) or (row.get("blitzes") or 0) >= 8 and pos not in (EDGE_POS | INT_POS | S_POS | CB_POS)

    def is_cover(row):
        pos = str(row.get("stat_pos") or "").upper()
        return pos in S_POS | CB_POS | LB_POS or (row.get("cov_tgt") or 0) >= 15

    league = {
        "press_pg": avg("press_pg", 4, require=is_rusher),
        "press_rate": avg("press_rate", 4, "g", require=is_rusher),
        "splash_pg": avg("splash_pg", 4, require=is_rusher),
        "cov_ypt": avg("cov_ypt", 15, "cov_tgt", require=is_cover),
        "cov_rating": avg("cov_rating", 15, "cov_tgt", require=is_cover),
        "tgt_epa": avg("tgt_epa", 25, "tgt_n"),
        "tgt_sr": avg("tgt_sr", 25, "tgt_n"),
        "qb_epa": avg("qb_epa", 80, "qb_n"),
        "qb_sr": avg("qb_sr", 80, "qb_n"),
        "qb_cpoe": avg("qb_cpoe", 80, "qb_n"),
        "rush_epa": avg("rush_epa", 40, "rush_n"),
        "rush_sr": avg("rush_sr", 40, "rush_n"),
        "blitz_rate": avg("blitz_rate", 4, require=is_lb),
        "press_to_sack": avg("press_to_sack", 8, "press", require=is_rusher),
        "qb_press_to_sack": avg("qb_press_to_sack", 1, "qb_press_faced"),
    }

    # Shrink player rates.
    for row in store.values():
        g = row.get("g") or 0
        if row.get("press_pg") is not None:
            row["press_pg"] = _shrink(row["press_pg"], g, league["press_pg"], 6)
        if row.get("press_rate") is not None:
            n = row.get("press_db") or row.get("blitz_db") or g
            row["press_rate"] = _shrink(row["press_rate"], n, league.get("press_rate"), 80)
        if row.get("splash_pg") is not None:
            row["splash_pg"] = _shrink(row["splash_pg"], g, league["splash_pg"], 6)
        if row.get("cov_ypt") is not None:
            row["cov_ypt"] = _shrink(row["cov_ypt"], row.get("cov_tgt") or 0, league["cov_ypt"], 25)
        if row.get("cov_rating") is not None:
            row["cov_rating"] = _shrink(row["cov_rating"], row.get("cov_tgt") or 0, league["cov_rating"], 25)
        if row.get("tgt_epa") is not None:
            row["tgt_epa"] = _shrink(row["tgt_epa"], row.get("tgt_n") or 0, league["tgt_epa"], 30)
        if row.get("tgt_sr") is not None:
            row["tgt_sr"] = _shrink(row["tgt_sr"], row.get("tgt_n") or 0, league["tgt_sr"], 30)
        if row.get("qb_epa") is not None:
            row["qb_epa"] = _shrink(row["qb_epa"], row.get("qb_n") or 0, league["qb_epa"], 120)
        if row.get("qb_sr") is not None:
            row["qb_sr"] = _shrink(row["qb_sr"], row.get("qb_n") or 0, league["qb_sr"], 120)
        if row.get("qb_cpoe") is not None:
            row["qb_cpoe"] = _shrink(row["qb_cpoe"], row.get("qb_n") or 0, league["qb_cpoe"], 120)
        if row.get("rush_epa") is not None:
            row["rush_epa"] = _shrink(row["rush_epa"], row.get("rush_n") or 0, league["rush_epa"], 50)
        if row.get("rush_sr") is not None:
            row["rush_sr"] = _shrink(row["rush_sr"], row.get("rush_n") or 0, league["rush_sr"], 50)
        if row.get("blitz_rate") is not None:
            row["blitz_rate"] = _shrink(row["blitz_rate"], g, league["blitz_rate"], 6)
        if row.get("press_to_sack") is not None:
            row["press_to_sack"] = _shrink(row["press_to_sack"], row.get("press") or 0, league["press_to_sack"], 12)
        if row.get("qb_press_to_sack") is not None:
            row["qb_press_to_sack"] = _shrink(row["qb_press_to_sack"], row.get("qb_press_faced") or 0, league["qb_press_to_sack"], 20)

    # Team OL allowed rates (pressures and sacks per dropback).
    team_out = {}
    press_rates = []
    sack_rates = []
    for club, rec in teams.items():
        off_db = rec.get("off_dropbacks") or 0
        sack_allow = (rec.get("sacks_allowed") or 0) / off_db if off_db else None
        press_allow = (rec.get("press_allowed") or 0) / off_db if off_db and rec.get("press_allowed") else None
        rec["sack_allow"] = sack_allow
        rec["press_allow"] = press_allow
        if press_allow is not None:
            press_rates.append(press_allow)
        if sack_allow is not None:
            sack_rates.append(sack_allow)
    league["press_allow"] = sum(press_rates) / len(press_rates) if press_rates else None
    league["sack_allow"] = sum(sack_rates) / len(sack_rates) if sack_rates else None
    for club, rec in teams.items():
        g = rec.get("off_games") or rec.get("games") or 0
        if rec.get("press_allow") is not None:
            rec["press_allow"] = _shrink(rec["press_allow"], g, league["press_allow"], 4)
        if rec.get("sack_allow") is not None:
            rec["sack_allow"] = _shrink(rec["sack_allow"], g, league["sack_allow"], 4)
        team_out[club] = {
            "games": int(rec.get("off_games") or rec.get("games") or 0),
            "dropbacks": int(rec.get("off_dropbacks") or rec.get("dropbacks") or 0),
            "press_allow": rec.get("press_allow"),
            "sack_allow": rec.get("sack_allow"),
        }

    # Compact player payload.
    packed = []
    for row in store.values():
        item = _pack_player(row)
        if item:
            packed.append(item)

    for key, value in list(league.items()):
        if isinstance(value, float):
            league[key] = round(value, 5)

    return {
        "season": season,
        "week": week,
        "players": packed,
        "teams": team_out,
        "league": league,
        "sources": sources,
        "missing": missing,
        "edge_sides": edge_sides or {},
    }


def _pack_player(row: dict) -> dict | None:
    if not row.get("key"):
        return None
    out = {"name": row.get("name"), "team": row.get("team"), "key": row["key"], "pkey": row.get("pkey"), "g": row.get("g") or 0, "pos": row.get("stat_pos")}
    for field in (
        "press_pg", "press_rate", "press_db", "splash_pg", "press", "splash", "press_to_sack",
        "hurries", "hurries_pg", "hurry_rate", "hits", "hits_pg", "hit_rate", "comb", "comb_pg",
        "cov_ypt", "cov_rating", "cov_tgt", "cov_cmp", "cov_comp", "cov_td",
        "tgt_epa", "tgt_sr", "tgt_n",
        "qb_epa", "qb_sr", "qb_cpoe", "qb_n", "qb_press_to_sack",
        "rush_epa", "rush_sr", "rush_n",
        "blitz_rate", "blitz_pg", "blitzes", "blitz_db",
    ):
        value = row.get(field)
        if isinstance(value, float):
            out[field] = round(value, 5)
        elif value is not None:
            out[field] = value
    return out


def _index(rates: dict) -> dict:
    found = {}
    for row in rates.get("players") or []:
        if row.get("key"):
            found[row["key"]] = row
            if row.get("team"):
                found[f"{row['key']}|{team(row['team'])}"] = row
        if row.get("pkey") and row.get("team"):
            found.setdefault(f"{row['pkey']}|{team(row['team'])}", row)
    return found


def _lookup(index: dict, name, club=None):
    key = name_key(name)
    if not key:
        return None
    if club:
        hit = index.get(f"{key}|{team(club)}")
        if hit:
            return hit
        pk = person_key(name)
        if pk:
            hit = index.get(f"{pk}|{team(club)}")
            if hit:
                return hit
    return index.get(key)


def _stamp_unit(stats: dict) -> dict:
    keep = {}
    for field in (
        "press_pg", "press_rate", "press_db", "splash_pg", "press_to_sack", "g",
        "hurries", "hurries_pg", "hurry_rate", "hits", "hits_pg", "hit_rate", "comb", "comb_pg",
        "cov_ypt", "cov_rating", "cov_tgt", "cov_cmp", "cov_comp", "cov_td",
        "tgt_epa", "tgt_sr", "tgt_n",
        "qb_epa", "qb_sr", "qb_cpoe", "qb_n", "qb_press_to_sack",
        "rush_epa", "rush_sr", "rush_n",
        "blitz_rate", "blitz_pg", "blitzes",
    ):
        if stats.get(field) is not None:
            keep[field] = stats[field]
    return keep


def apply(spec: dict, rates: dict) -> dict:
    """Stamp unit rates onto every side and player. Never raises past this wrapper."""
    try:
        if not isinstance(spec, dict) or not rates:
            return {"stamped": 0}
        index = _index(rates)
        sides = rates.get("edge_sides") or {}
        league = spec.setdefault("league", {})
        league["unit"] = rates.get("league") or {}
        stamped = 0
        for key in ("away", "home"):
            side = spec.get(key)
            if not isinstance(side, dict):
                continue
            club = team(side.get("team"))
            side["unit_ol"] = (rates.get("teams") or {}).get(club) or {}
            for row in _iter_rows(side):
                stats = _lookup(index, row.get("name"), club) or _lookup(index, row.get("name"))
                if stats:
                    row["unit"] = _stamp_unit(stats)
                    stamped += 1
                side_tag = _side_from_pos(row.get("pos") or row.get("position") or row.get("group"))
                if not side_tag:
                    nk = name_key(row.get("name"))
                    side_tag = sides.get(f"{nk}|{club}") or sides.get(nk)
                if side_tag:
                    row["edge_side"] = side_tag
        return {"stamped": stamped}
    except Exception:
        return {"stamped": 0}


def _iter_rows(side: dict):
    for key in ("players", "ol", "dl", "cb", "lb", "s", "roster"):
        for row in side.get(key) or []:
            if isinstance(row, dict):
                yield row


def _pos(row: dict) -> str:
    return str(row.get("pos") or row.get("position") or "").upper().replace("-", "").replace(" ", "")


def _group(row: dict) -> str:
    return str(row.get("group") or row.get("group_name") or "").lower()


def _role(row: dict) -> str | None:
    pos = _pos(row)
    group = _group(row)
    if pos in S_POS or group == "s":
        return "S"
    if pos in CB_POS or group == "cb":
        return "CB"
    if pos in LEFT_EDGE or pos in RIGHT_EDGE or group == "edge" or pos in {"DE", "EDGE"}:
        return "EDGE"
    if pos in INT_POS or group == "interior":
        return "INT"
    if pos in LB_POS or group == "lb":
        return "LB"
    if pos in LT_POS:
        return "LT"
    if pos in RT_POS:
        return "RT"
    if pos in {"LG"}:
        return "LG"
    if pos in {"RG"}:
        return "RG"
    if pos in C_POS:
        return "C"
    if pos in T_POS:
        return "T"
    if pos in G_POS:
        return "G"
    if pos == "QB":
        return "QB"
    if pos == "RB" or pos == "FB":
        return "RB"
    if pos == "WR":
        return "WR"
    if pos == "TE":
        return "TE"
    return None


def _edge_side(row: dict) -> str | None:
    if row.get("edge_side") in {"L", "R"}:
        return row["edge_side"]
    return _side_from_pos(_pos(row))


def _active(row: dict) -> bool:
    return not _is_out(row)


def _unit(row: dict) -> dict:
    blob = row.get("unit")
    return blob if isinstance(blob, dict) else {}


def _vs(value, league, scale) -> float:
    if value is None or league is None or not scale:
        return 0.0
    return _clamp((float(value) - float(league)) / float(scale), -1.0, 1.0)


def _last_name(row: dict) -> str:
    parts = [p for p in str((row or {}).get("name") or "").replace(".", " ").split() if p and p.lower().rstrip(".") not in SUFFIXES]
    return parts[-1] if parts else ""


def _mean(values: list[float]) -> float | None:
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)


def _collect(side: dict) -> dict[str, list]:
    """Dedupe unit people on a side and bucket them by role."""
    best: dict[str, dict] = {}
    for row in _iter_rows(side):
        key = name_key(row.get("name"))
        if not key:
            continue
        role = _role(row)
        prev = best.get(key)
        # Prefer the copy with a specific trench/coverage slot and unit stats.
        score = (2 if _unit(row) else 0) + (2 if role in {"EDGE", "INT", "LT", "RT", "LG", "RG", "C", "S", "CB", "LB"} else 1 if role else 0) + (1 if _edge_side(row) else 0)
        prev_score = -1
        if prev is not None:
            prev_score = (2 if _unit(prev) else 0) + (2 if _role(prev) in {"EDGE", "INT", "LT", "RT", "LG", "RG", "C", "S", "CB", "LB"} else 1 if _role(prev) else 0)
        if prev is None or score > prev_score:
            item = dict(row)
            item["_role"] = role
            best[key] = item
        elif prev is not None and _unit(row) and not _unit(prev):
            prev["unit"] = row["unit"]
        if prev is not None and _edge_side(row) and not _edge_side(prev):
            prev["edge_side"] = row["edge_side"]
    buckets = defaultdict(list)
    for item in best.values():
        if item.get("_role"):
            buckets[item["_role"]].append(item)
    return buckets


def _rush_score(row: dict, league: dict) -> float | None:
    unit = _unit(row)
    splash = _vs(unit.get("splash_pg"), league.get("splash_pg"), 2.0)
    press = _vs(unit.get("press_pg"), league.get("press_pg"), 1.6)
    rate = _vs(unit.get("press_rate"), league.get("press_rate"), 0.04)
    if unit.get("splash_pg") is None and unit.get("press_pg") is None and unit.get("press_rate") is None:
        return None
    parts = []
    if unit.get("splash_pg") is not None:
        parts.append(0.45 * splash)
    if unit.get("press_rate") is not None:
        parts.append(0.35 * rate)
    elif unit.get("press_pg") is not None:
        parts.append(0.35 * press)
    if unit.get("press_pg") is not None and unit.get("press_rate") is not None:
        parts.append(0.20 * press)
    return sum(parts) if parts else None


def _ol_score(row: dict | None, team_ol: dict, league: dict) -> float:
    """Higher is better protection. Individual OL allowed rates are usually missing."""
    unit = _unit(row) if row else {}
    press = unit.get("press_allow") if unit.get("press_allow") is not None else (team_ol or {}).get("press_allow")
    sack = unit.get("sack_allow") if unit.get("sack_allow") is not None else (team_ol or {}).get("sack_allow")
    # Lower allowed rates are better, so flip the vs-league sign.
    parts = []
    if press is not None and league.get("press_allow"):
        parts.append(-_vs(press, league.get("press_allow"), 0.08))
    if sack is not None and league.get("sack_allow"):
        parts.append(-_vs(sack, league.get("sack_allow"), 0.03))
    if not parts:
        return 0.0
    return sum(parts) / len(parts)


def _best_active(rows: list, roles: set[str] | None = None) -> dict | None:
    live = [row for row in rows if _active(row) and (roles is None or row.get("_role") in roles)]
    if not live:
        return None
    live.sort(key=lambda row: (row.get("depth") if row.get("depth") is not None else 99, -float((_unit(row) or {}).get("g") or 0)))
    return live[0]


def _active_scored(rows: list, scorer, limit=3) -> list[tuple[dict, float]]:
    found = []
    for row in rows:
        if not _active(row):
            continue
        score = scorer(row)
        if score is None:
            continue
        found.append((row, score))
    found.sort(key=lambda item: -abs(item[1]))
    return found[:limit]


def unit_impact(side: dict, opp: dict, league: dict | None = None) -> dict:
    """Injury-aware unit edges. Each unit is capped at ±12%, LB blitz at ±6%."""
    empty = {
        "sack": 1.0, "comp": 1.0, "ypa": 1.0, "int": 1.0,
        "ypt": 1.0, "expl": 1.0, "td": 1.0, "catch": {}, "ypc": {},
        "hot_tgt": 1.0, "hot_catch": 1.0, "lines": [], "blitz": [],
    }
    try:
        league = (league or (side or {}).get("_league") or {}).get("unit") or (league or {})
        if "unit" in (league or {}) and isinstance(league.get("unit"), dict) and "press_pg" not in league:
            league = league["unit"]
        # Allow passing the full spec league blob.
        buckets_off = _collect(side or {})
        buckets_def = _collect(opp or {})
        team_ol = (side or {}).get("unit_ol") or {}
        opp_name = (opp or {}).get("team") or "Opp"
        own_name = (side or {}).get("team") or "Off"
        lines = []

        def matchup(rushers, ol_row, label):
            scores = []
            names = []
            for row in rushers:
                if not _active(row):
                    continue
                rush = _rush_score(row, league)
                if rush is None:
                    continue
                prot = _ol_score(ol_row, team_ol, league)
                scores.append(_clamp(rush - 0.65 * prot, -1.0, 1.0))
                names.append(row)
            if not scores:
                return 0.0, []
            # Starters weigh more; cap at two.
            names = names[:2]
            scores = scores[:2]
            avg = sum(scores) / len(scores)
            return avg, names

        left_edges = [r for r in buckets_def.get("EDGE", []) if _edge_side(r) == "L"]
        right_edges = [r for r in buckets_def.get("EDGE", []) if _edge_side(r) == "R"]
        unknown_edges = [r for r in buckets_def.get("EDGE", []) if _edge_side(r) not in {"L", "R"}]
        lt = _best_active(buckets_off.get("LT", []) + buckets_off.get("T", []))
        rt = _best_active(buckets_off.get("RT", []) + ([r for r in buckets_off.get("T", []) if r is not lt] if lt else buckets_off.get("T", [])))
        # If we only have generic tackles, use the team tackle average for both sides.
        if lt is None and rt is None:
            tackles = [r for r in buckets_off.get("T", []) if _active(r)]
            lt = tackles[0] if tackles else None
            rt = tackles[1] if len(tackles) > 1 else lt

        left_score, left_names = matchup(left_edges, rt, "LDE/LOLB vs RT")
        right_score, right_names = matchup(right_edges, lt, "RDE/ROLB vs LT")
        unk_ol = None
        if unknown_edges:
            # Unknown side uses the edge-vs-tackles average.
            unk_score_a, _ = matchup(unknown_edges, lt, "edge vs T")
            unk_score_b, names_b = matchup(unknown_edges, rt, "edge vs T")
            unk_score = _mean([unk_score_a, unk_score_b]) or 0.0
            unknown_used = unknown_edges[:2]
        else:
            unk_score, unknown_used = 0.0, []

        edge_parts = [s for s in (left_score, right_score, unk_score if unknown_used else None) if s]
        # Use 0-parts too if they came from real matchups with names
        edge_vals = []
        if left_names:
            edge_vals.append(left_score)
        if right_names:
            edge_vals.append(right_score)
        if unknown_used:
            edge_vals.append(unk_score)
        edge = _mean(edge_vals) or 0.0

        guards = [r for r in buckets_off.get("LG", []) + buckets_off.get("RG", []) + buckets_off.get("G", []) + buckets_off.get("C", []) if _active(r)]
        center = _best_active(buckets_off.get("C", []))
        interior = [r for r in buckets_def.get("INT", []) if _active(r)]
        int_score, int_names = matchup(interior, center or (guards[0] if guards else None), "INT vs G/C")

        trench = _clamp(0.65 * edge + 0.35 * int_score, -1.0, 1.0)
        sack_pts = _clamp(trench * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
        comp_pts = _clamp(-trench * 0.7 * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
        ypa_pts = _clamp(-trench * 0.8 * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
        int_pts = _clamp(trench * 0.5 * UNIT_CAP, -UNIT_CAP, UNIT_CAP)

        def name_list(rows):
            bits = []
            for row in (rows or [])[:2]:
                n = _last_name(row)
                if not n:
                    continue
                rate = (_unit(row) or {}).get("press_rate")
                bits.append(f"{n} ({rate:.0%} prss)" if rate is not None else n)
            return ", ".join(bits)

        if left_names and abs(left_score) >= 0.12:
            lines.append(f"{opp_name} LDE/LOLB {name_list(left_names)} vs {own_name} RT: sack {left_score * UNIT_CAP:+.0%}")
        if right_names and abs(right_score) >= 0.12:
            lines.append(f"{opp_name} RDE/ROLB {name_list(right_names)} vs {own_name} LT: sack {right_score * UNIT_CAP:+.0%}")
        if unknown_used and abs(unk_score) >= 0.12 and not left_names and not right_names:
            lines.append(f"{opp_name} edge {name_list(unknown_used)} vs {own_name} tackles: sack {unk_score * UNIT_CAP:+.0%}")
        if int_names and abs(int_score) >= 0.12:
            lines.append(f"{opp_name} interior {name_list(int_names)} vs {own_name} G/C: sack {int_score * UNIT_CAP:+.0%}")

        # Coverage: lower YPT / rating is better for the defense.
        def cov_score(row):
            unit = _unit(row)
            if unit.get("cov_tgt") is None or (unit.get("cov_tgt") or 0) < 8:
                return None
            ypt = -_vs(unit.get("cov_ypt"), league.get("cov_ypt"), 2.4)
            rating = -_vs(unit.get("cov_rating"), league.get("cov_rating"), 25.0)
            if unit.get("cov_ypt") is None and unit.get("cov_rating") is None:
                return None
            return 0.55 * (ypt if unit.get("cov_ypt") is not None else rating) + 0.45 * (rating if unit.get("cov_rating") is not None else ypt)

        def unit_avg(role, weight_note):
            scored = _active_scored(buckets_def.get(role, []), cov_score, 3)
            if not scored:
                return 0.0, []
            # Prefer higher coverage sample / starting depth already in _active_scored abs sort; re-sort by depth.
            scored.sort(key=lambda item: item[0].get("depth") if item[0].get("depth") is not None else 99)
            scored = scored[:2]
            return sum(s for _, s in scored) / len(scored), [r for r, _ in scored]

        s_score, s_names = unit_avg("S", "S")
        cb_score, cb_names = unit_avg("CB", "CB")
        lb_cov, lb_cov_names = unit_avg("LB", "LB")
        cover = _clamp(0.4 * s_score + 0.4 * cb_score + 0.2 * lb_cov, -1.0, 1.0)
        # Positive cover = defense is good = offense YPT down.
        ypt_pts = _clamp(-cover * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
        expl_pts = _clamp(-cover * 0.8 * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
        td_pts = _clamp(-cover * 0.9 * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
        if s_names and abs(s_score) >= 0.12:
            lines.append(f"{opp_name} S {name_list(s_names)} coverage: WR/TE YPT {-s_score * UNIT_CAP:+.0%}")
        if cb_names and abs(cb_score) >= 0.12:
            lines.append(f"{opp_name} CB {name_list(cb_names)} coverage: WR/TE YPT {-cb_score * UNIT_CAP:+.0%}")
        if lb_cov_names and abs(lb_cov) >= 0.15:
            lines.append(f"{opp_name} LB {name_list(lb_cov_names)} coverage: WR/TE YPT {-lb_cov * UNIT_CAP:+.0%}")

        # Own skill efficiency (applied per player in apply_unit_impact; lines for stars).
        skill_lines = []
        for row in (side or {}).get("players") or []:
            if not _active(row):
                continue
            unit = _unit(row)
            pos = _pos(row)
            if pos in {"WR", "TE"} and (unit.get("tgt_n") or 0) >= 25:
                z = 0.55 * _vs(unit.get("tgt_epa"), league.get("tgt_epa"), 0.35) + 0.45 * _vs(unit.get("tgt_sr"), league.get("tgt_sr"), 0.12)
                if abs(z) >= 0.18:
                    epa = unit.get("tgt_epa")
                    sr = unit.get("tgt_sr")
                    skill_lines.append(
                        f"{own_name} {row.get('name')}: {epa:+.2f} EPA/tgt, {sr:.0%} success · catch {z * 0.08:+.0%}"
                    )
            if pos == "QB" and (unit.get("qb_n") or 0) >= 80:
                z = 0.4 * _vs(unit.get("qb_epa"), league.get("qb_epa"), 0.16) + 0.3 * _vs(unit.get("qb_sr"), league.get("qb_sr"), 0.08) + 0.3 * _vs(unit.get("qb_cpoe"), league.get("qb_cpoe"), 3.5)
                if abs(z) >= 0.18:
                    skill_lines.append(f"{own_name} {row.get('name')}: {unit.get('qb_cpoe'):+.1f} CPOE · pass {z * UNIT_CAP:+.0%}")
            if pos == "RB" and (unit.get("rush_n") or 0) >= 40:
                z = 0.6 * _vs(unit.get("rush_epa"), league.get("rush_epa"), 0.12) + 0.4 * _vs(unit.get("rush_sr"), league.get("rush_sr"), 0.08)
                if abs(z) >= 0.18:
                    skill_lines.append(f"{own_name} {row.get('name')}: rush EPA {unit.get('rush_epa'):+.2f} · YPC {z * UNIT_CAP:+.0%}")
        lines.extend(skill_lines[:4])

        # LB blitz percentage (active linebackers only).
        blitz_rows = []
        rates = []
        for row in buckets_def.get("LB", []):
            if not _active(row):
                continue
            # Skip safeties that landed in the lb bucket.
            if _role(row) == "S" or _pos(row) in S_POS:
                continue
            unit = _unit(row)
            if unit.get("blitz_rate") is None:
                continue
            rates.append(unit["blitz_rate"])
            blitz_rows.append((row, unit["blitz_rate"], unit.get("blitz_pg")))
        blitz_rows.sort(key=lambda item: -(item[1] or 0))
        team_blitz = sum(rates) / len(rates) if rates else None
        blitz_z = _vs(team_blitz, league.get("blitz_rate"), 0.12) if team_blitz is not None else 0.0
        blitz_pts = _clamp(blitz_z * BLITZ_CAP, -BLITZ_CAP, BLITZ_CAP)
        if blitz_rows and team_blitz is not None:
            who = ", ".join(
                f"{_last_name(r)} {rate:.0%}" + (f" ({pg:.1f}/g)" if pg is not None else "")
                for r, rate, pg in blitz_rows[:3]
            )
            lines.append(f"{opp_name} LB blitz {team_blitz:.0%} ({who}) · sack {blitz_pts:+.0%}, RB/TE hot routes {blitz_pts:+.0%}")

        return {
            "sack": 1.0 + sack_pts + blitz_pts,
            "comp": 1.0 + comp_pts,
            "ypa": 1.0 + ypa_pts - 0.5 * blitz_pts,  # time-to-throw proxy when a blitz comes
            "int": 1.0 + int_pts,
            "ypt": 1.0 + ypt_pts,
            "expl": 1.0 + expl_pts,
            "td": 1.0 + td_pts,
            "hot_tgt": 1.0 + blitz_pts,
            "hot_catch": 1.0 + blitz_pts,
            "lines": lines,
            "blitz": [{"name": r.get("name"), "rate": rate, "pg": pg} for r, rate, pg in blitz_rows],
            "league": {"blitz_rate": league.get("blitz_rate")},
        }
    except Exception:
        return empty


def apply_unit_impact(live: list, qb: dict | None, impact: dict, sack: float, *, league: dict | None = None) -> float:
    """Apply unit multipliers to the already-built live players. Caps already baked in."""
    if not impact:
        return sack
    league_unit = (league or {}).get("unit") or league or {}
    if qb is not None:
        unit = _unit(qb)
        skill = 0.0
        if (unit.get("qb_n") or 0) >= 80:
            skill = 0.4 * _vs(unit.get("qb_epa"), league_unit.get("qb_epa"), 0.16) + 0.3 * _vs(unit.get("qb_sr"), league_unit.get("qb_sr"), 0.08) + 0.3 * _vs(unit.get("qb_cpoe"), league_unit.get("qb_cpoe"), 3.5)
            skill = _clamp(skill * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
        pts = 0.0
        if unit.get("qb_press_to_sack") is not None and league_unit.get("qb_press_to_sack") is not None:
            pts = _clamp(_vs(unit.get("qb_press_to_sack"), league_unit.get("qb_press_to_sack"), 0.15) * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
        if qb.get("_ypa_abs"):
            qb["_ypa_abs"] = _clamp(float(qb["_ypa_abs"]) * impact["ypa"] * (1.0 + skill), 5.2, 8.0)
        if qb.get("_comp"):
            qb["_comp"] = _clamp(float(qb["_comp"]) * impact["comp"] * (1.0 + 0.8 * skill), 0.54, 0.72)
        if qb.get("_int"):
            qb["_int"] = _clamp(float(qb["_int"]) * impact["int"], 0.012, 0.05)
        if qb.get("_cal_pyd") is not None:
            qb["_cal_pyd"] = float(qb["_cal_pyd"]) * impact["ypa"] * (1.0 + skill)
        sack = sack * impact["sack"] * (1.0 + 0.6 * pts)
    for player in live or []:
        pos = str(player.get("pos") or "").upper()
        unit = _unit(player)
        if pos in {"WR", "TE"}:
            z = 0.0
            if (unit.get("tgt_n") or 0) >= 25:
                z = 0.55 * _vs(unit.get("tgt_epa"), league_unit.get("tgt_epa"), 0.35) + 0.45 * _vs(unit.get("tgt_sr"), league_unit.get("tgt_sr"), 0.12)
                z = _clamp(z * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
            if player.get("_ypr"):
                player["_ypr"] = _clamp(float(player["_ypr"]) * impact["ypt"] * impact["expl"] * (1.0 + z), 7.5, 16.0)
            if player.get("_open"):
                player["_open"] = _clamp(float(player["_open"]) * (1.0 + 0.6 * z), 0.8, 1.28)
            if player.get("catch"):
                player["catch"] = _clamp(float(player["catch"]) * (1.0 + 0.7 * z), 0.55, 0.82)
            if player.get("_cal_yds") is not None:
                player["_cal_yds"] = float(player["_cal_yds"]) * impact["ypt"] * (1.0 + z)
            if player.get("_td_boost"):
                player["_td_boost"] = _clamp(float(player["_td_boost"]) * impact["td"] * (1.0 + 0.8 * z), 0.6, 1.8)
            # Keep target share mostly as-is; only a light blend.
            if player.get("_weight") and z:
                player["_weight"] = float(player["_weight"]) * (1.0 + 0.35 * z)
            if pos == "TE" and player.get("_weight"):
                player["_weight"] = float(player["_weight"]) * impact.get("hot_tgt", 1.0)
                if player.get("catch"):
                    player["catch"] = _clamp(float(player["catch"]) * impact.get("hot_catch", 1.0), 0.55, 0.85)
        if pos == "RB":
            z = 0.0
            if (unit.get("rush_n") or 0) >= 40:
                z = _clamp((0.6 * _vs(unit.get("rush_epa"), league_unit.get("rush_epa"), 0.12) + 0.4 * _vs(unit.get("rush_sr"), league_unit.get("rush_sr"), 0.08)) * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
            rec = 0.0
            if (unit.get("tgt_n") or 0) >= 15:
                rec = _clamp(_vs(unit.get("tgt_epa"), league_unit.get("tgt_epa"), 0.30) * UNIT_CAP, -UNIT_CAP, UNIT_CAP)
            if player.get("_ypc"):
                player["_ypc"] = _clamp(float(player["_ypc"]) * (1.0 + z), 2.4, 6.8)
            if player.get("_ypr") and rec:
                player["_ypr"] = _clamp(float(player["_ypr"]) * (1.0 + rec), 5.0, 14.0)
            if player.get("_weight"):
                player["_weight"] = float(player["_weight"]) * impact.get("hot_tgt", 1.0)
            if player.get("catch"):
                player["catch"] = _clamp(float(player["catch"]) * impact.get("hot_catch", 1.0), 0.55, 0.88)
    return sack
