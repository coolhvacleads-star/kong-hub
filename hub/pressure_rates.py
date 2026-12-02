"""Blitz and pressure inputs for the sim, from free nflverse release files.

Sources (all public nflverse-data GitHub releases):
- Blitz: FTN charting n_blitzers > 0 on 2026 dropbacks (play_by_play joined to ftn_charting).
- Defensive pressure rate: PFR weekly advanced passing times_pressured, summed against each
  defense, divided by the nflverse dropbacks that defense faced in the same games (2026).
- QB pressured-vs-clean splits: 2025 pbp_participation was_pressure joined to 2025
  play_by_play (completion %, yards per attempt, sack rate, scramble rate per dropback).
  2026 play-level pressure is qb_hit or sack (hurries are not tagged on 2026 pbp);
  those splits are blended with 2025 participation was_pressure. PFR times_pressured_pct
  is the QB's 2026 pressure % faced.
Only weeks before the target week are used. Every rate is shrunk toward the league value.
"""

from __future__ import annotations

import io
from collections import defaultdict

import pandas as pd

BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
URLS = {
    "pbp": BASE + "pbp/play_by_play_{year}.parquet",
    "ftn": BASE + "ftn_charting/ftn_charting_{year}.parquet",
    "part": BASE + "pbp_participation/pbp_participation_{year}.parquet",
    "pfr_pass": BASE + "pfr_advstats/advstats_week_pass_{year}.parquet",
}
PBP_COLS = [
    "game_id", "play_id", "season_type", "week", "posteam", "defteam", "passer_player_name",
    "qb_dropback", "qb_scramble", "sack", "pass_attempt", "complete_pass", "passing_yards",
    "interception", "pass_touchdown", "play_type", "rusher_player_name", "qb_hit",
]
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
ALIAS = {"LA": "LAR", "STL": "LAR", "SD": "LAC", "OAK": "LV", "JAC": "JAX", "WSH": "WAS"}


def team(code) -> str:
    text = str(code or "").upper()
    return ALIAS.get(text, text)


def person_key(name) -> str | None:
    """First initial plus last name, so 'D.Maye' and 'Drake Maye' meet."""
    text = str(name or "").replace(".", " ").replace("'", "").replace("’", "")
    parts = [part for part in text.split() if part and part.lower() not in SUFFIXES]
    if len(parts) < 2:
        return None
    return f"{parts[0][0].lower()}|{parts[-1].lower()}"


def _shrink(value, n, league, prior):
    if value is None or league is None:
        return league
    w = n / (n + prior) if n > 0 else 0.0
    return w * value + (1.0 - w) * league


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
        return pd.read_parquet(io.BytesIO(body), columns=columns)
    return load


def _split(frame: pd.DataFrame) -> dict:
    att = frame[(frame.pass_attempt == 1) & (frame.sack != 1)]
    drops = len(frame)
    if not drops:
        return {}
    return {
        "comp": float(att.complete_pass.fillna(0).mean()) if len(att) else None,
        "ypa": float(att.passing_yards.fillna(0).sum() / len(att)) if len(att) else None,
        "sack": float((frame.sack == 1).mean()),
        "scr": float((frame.qb_scramble == 1).mean()),
        "int": float(att.interception.fillna(0).mean()) if len(att) else None,
        "n": int(drops),
        "att": int(len(att)),
    }


def build(season: int, week: int, data_dir=None, loader=None) -> dict:
    load = loader or _default_loader(data_dir)
    missing: list[str] = []
    pbp = load("pbp", season, PBP_COLS)
    pbp = pbp[pbp.season_type.astype(str).str.upper().eq("REG") & (pbp.week < week)].copy()
    pbp["off"] = pbp.posteam.map(team)
    pbp["def"] = pbp.defteam.map(team)
    pbp["play_id"] = pbp.play_id.astype("int64")
    pbp["passer_player_name"] = pbp.passer_player_name.fillna(pbp.rusher_player_name.where(pbp.qb_scramble == 1))
    drops = pbp[(pbp.qb_dropback == 1) & pbp.passer_player_name.notna()].copy()
    drops["pkey"] = drops.passer_player_name.map(person_key)

    league: dict = {}
    defense: dict = defaultdict(dict)
    qbs: dict = defaultdict(dict)

    # Blitz (FTN 2026).
    try:
        ftn = load("ftn", season, ["nflverse_game_id", "nflverse_play_id", "n_blitzers", "week"])
        ftn = ftn[ftn.week < week].copy()
        ftn["nflverse_play_id"] = ftn.nflverse_play_id.astype("int64")
        bl = drops.merge(ftn[["nflverse_game_id", "nflverse_play_id", "n_blitzers"]], left_on=["game_id", "play_id"], right_on=["nflverse_game_id", "nflverse_play_id"], how="inner")
        bl["blitz"] = bl.n_blitzers.fillna(0) > 0
        lb = float(bl.blitz.mean()) if len(bl) else None
        league["blitz"] = None if lb is None else round(lb, 4)
        league["blitz_n"] = int(len(bl))
        for club, grp in bl.groupby("def"):
            defense[club]["blitz_rate"] = round(_shrink(float(grp.blitz.mean()), len(grp), lb, 80), 4)
            defense[club]["blitz_n"] = int(len(grp))
        base_all = _split(bl)
        blitz_all = _split(bl[bl.blitz])
        for (club, pk), grp in bl.groupby(["off", "pkey"]):
            if pk is None or len(grp) < 40:
                continue
            base = _split(grp)
            blz = _split(grp[grp.blitz])
            if not blz or blz.get("n", 0) < 8:
                continue
            qbs[f"{pk}|{club}"].update({
                "qb_base_comp": base["comp"], "qb_base_ypa": base["ypa"], "qb_base_sack": base["sack"], "qb_base_int": base["int"],
                "qb_blitz_comp": blz["comp"], "qb_blitz_ypa": blz["ypa"], "qb_blitz_sack": blz["sack"], "qb_blitz_int": blz["int"],
                "qb_blitz_n": blz["n"],
            })
        league["blitz_split"] = {"base": base_all, "blitz": blitz_all}
    except Exception as exc:
        missing.append(f"ftn {season}: {type(exc).__name__}")

    # Defensive pressure rate (PFR weekly passing, times_pressured vs the defense).
    try:
        pfr_cols = ["game_id", "week", "team", "opponent", "pfr_player_name", "times_pressured", "times_sacked", "game_type"]
        try:
            pfr = load("pfr_pass", season, pfr_cols + ["times_pressured_pct"])
        except Exception:
            pfr = load("pfr_pass", season, pfr_cols)
        pfr = pfr[(pfr.week < week) & pfr.game_type.astype(str).str.upper().eq("REG")].copy()
        pfr["opp"] = pfr.opponent.map(team)
        pfr["club"] = pfr.team.map(team)
        pressures = pfr.groupby(["game_id", "opp"]).times_pressured.sum()
        faced = drops.groupby(["game_id", "def"]).size()
        rows = []
        for (game_id, club), count in pressures.items():
            dropbacks = faced.get((game_id, club))
            if dropbacks:
                rows.append((club, float(count), float(dropbacks)))
        frame = pd.DataFrame(rows, columns=["def", "press", "drops"])
        lp = float(frame.press.sum() / frame.drops.sum()) if len(frame) else None
        league["pressure"] = None if lp is None else round(lp, 4)
        league["pressure_n"] = int(frame.drops.sum()) if len(frame) else 0
        for club, grp in frame.groupby("def"):
            n = float(grp.drops.sum())
            defense[club]["pressure_rate"] = round(_shrink(float(grp.press.sum() / n), n, lp, 150), 4)
            defense[club]["pressure_n"] = int(n)
        pfr["pkey"] = pfr.pfr_player_name.map(person_key)
        own = pfr.groupby(["club", "pkey"])[["times_pressured", "times_sacked"]].sum()
    except Exception as exc:
        missing.append(f"pfr_pass {season}: {type(exc).__name__}")
        own = None

    # QB pressured vs clean (2025 participation was_pressure).
    prior_year = season - 1
    try:
        old = load("pbp", prior_year, PBP_COLS)
        old["passer_player_name"] = old.passer_player_name.fillna(old.rusher_player_name.where(old.qb_scramble == 1))
        old = old[old.season_type.astype(str).str.upper().eq("REG") & (old.qb_dropback == 1) & old.passer_player_name.notna()].copy()
        old["play_id"] = old.play_id.astype("int64")
        part = load("part", prior_year, ["nflverse_game_id", "play_id", "was_pressure"])
        part = part[part.was_pressure.notna()].copy()
        part["play_id"] = part.play_id.fillna(-1).astype("int64")
        tagged = old.merge(part, left_on=["game_id", "play_id"], right_on=["nflverse_game_id", "play_id"], how="inner")
        tagged["pressed"] = tagged.was_pressure.astype(str).str.lower().isin(["true", "1", "1.0"])
        tagged["pkey"] = tagged.passer_player_name.map(person_key)
        lp_split = _split(tagged[tagged.pressed])
        lc_split = _split(tagged[~tagged.pressed])
        league["press_split"] = lp_split
        league["clean_split"] = lc_split
        league["press_share_2025"] = round(float(tagged.pressed.mean()), 4)
        for pk, grp in tagged.groupby("pkey"):
            if pk is None:
                continue
            pr = _split(grp[grp.pressed])
            cl = _split(grp[~grp.pressed])
            if not pr or not cl:
                continue
            n = pr["n"]
            packed = {
                "qb_press_comp": _shrink(pr["comp"], pr["att"], lp_split["comp"], 60),
                "qb_clean_comp": _shrink(cl["comp"], cl["att"], lc_split["comp"], 60),
                "qb_press_ypa": _shrink(pr["ypa"], pr["att"], lp_split["ypa"], 60),
                "qb_clean_ypa": _shrink(cl["ypa"], cl["att"], lc_split["ypa"], 60),
                "qb_press_sack": _shrink(pr["sack"], n, lp_split["sack"], 60),
                "qb_clean_sack": _shrink(cl["sack"], cl["n"], lc_split["sack"], 60),
                "qb_press_int": _shrink(pr["int"], pr["att"], lp_split["int"], 60),
                "qb_clean_int": _shrink(cl["int"], cl["att"], lc_split["int"], 60),
                "qb_press_scr": _shrink(pr["scr"], n, lp_split["scr"], 60),
                "qb_clean_scr": _shrink(cl["scr"], cl["n"], lc_split["scr"], 60),
                "qb_press_n": int(n),
                "press_source": f"{prior_year} participation was_pressure",
            }
            qbs[f"{pk}|*"].update(packed)
    except Exception as exc:
        missing.append(f"participation {prior_year}: {type(exc).__name__}")

    # 2026 pressured-vs-clean from qb_hit or sack on the already-loaded pbp.
    # Hurries are not tagged at the play level in 2026, so this is a narrower pressure definition.
    try:
        if "qb_hit" in pbp.columns:
            drops = pbp[(pbp.qb_dropback == 1) & pbp.passer_player_name.notna()].copy()
            drops["pressed"] = (drops.qb_hit.fillna(0) == 1) | (drops.sack.fillna(0) == 1)
            drops["pkey"] = drops.passer_player_name.map(person_key)
            lp26 = _split(drops[drops.pressed])
            lc26 = _split(drops[~drops.pressed])
            if lp26 and lc26:
                league["press_split_2026"] = lp26
                league["clean_split_2026"] = lc26
                league["press_share_2026"] = round(float(drops.pressed.mean()), 4)
            for pk, grp in drops.groupby("pkey"):
                if pk is None:
                    continue
                pr = _split(grp[grp.pressed])
                cl = _split(grp[~grp.pressed])
                if not pr or not cl or pr["att"] < 15 or cl["att"] < 15:
                    continue
                now = {
                    "qb_press_comp": _shrink(pr["comp"], pr["att"], (lp26 or {}).get("comp"), 50),
                    "qb_clean_comp": _shrink(cl["comp"], cl["att"], (lc26 or {}).get("comp"), 50),
                    "qb_press_ypa": _shrink(pr["ypa"], pr["att"], (lp26 or {}).get("ypa"), 50),
                    "qb_clean_ypa": _shrink(cl["ypa"], cl["att"], (lc26 or {}).get("ypa"), 50),
                    "qb_press_sack": _shrink(pr["sack"], pr["n"], (lp26 or {}).get("sack"), 50),
                    "qb_clean_sack": _shrink(cl["sack"], cl["n"], (lc26 or {}).get("sack"), 50),
                    "qb_press_int": _shrink(pr["int"], pr["att"], (lp26 or {}).get("int"), 50),
                    "qb_clean_int": _shrink(cl["int"], cl["att"], (lc26 or {}).get("int"), 50),
                    "qb_press_n_2026": int(pr["n"]),
                    "qb_clean_n_2026": int(cl["n"]),
                }
                prev = qbs.get(f"{pk}|*") or {}
                blended = dict(prev)
                for stat in ("comp", "ypa", "sack", "int"):
                    pk_p, pk_c = f"qb_press_{stat}", f"qb_clean_{stat}"
                    if prev.get(pk_p) is not None and now.get(pk_p) is not None:
                        # Lean on 2026 (current year) while keeping the fuller 2025 tag.
                        w = min(0.7, pr["att"] / (pr["att"] + 80))
                        blended[pk_p] = w * now[pk_p] + (1 - w) * prev[pk_p]
                        blended[pk_c] = w * now[pk_c] + (1 - w) * prev[pk_c]
                    elif now.get(pk_p) is not None:
                        blended[pk_p] = now[pk_p]
                        blended[pk_c] = now[pk_c]
                blended.update({k: now[k] for k in ("qb_press_n_2026", "qb_clean_n_2026")})
                blended["press_source"] = "2026 qb_hit/sack blended with 2025 was_pressure" if prev.get("qb_press_comp") is not None else "2026 pbp qb_hit/sack (hurries not tagged)"
                qbs[f"{pk}|*"].update(blended)
        else:
            missing.append("2026 pbp missing qb_hit (pressured-vs-clean uses 2025 was_pressure only)")
    except Exception as exc:
        missing.append(f"2026 qb_hit splits: {type(exc).__name__}")

    # The QB's own 2026 sacks per pressure, blended into the pressured sack rate.
    if own is not None:
        for (club, pk), row in own.iterrows():
            if pk is None or float(row.times_pressured or 0) < 25:
                continue
            per = float(row.times_sacked or 0) / float(row.times_pressured)
            qbs[f"{pk}|{club}"]["qb_sack_per_press_2026"] = round(per, 4)
            qbs[f"{pk}|{club}"]["qb_press_2026_n"] = int(row.times_pressured)

    # QB pressure % faced from PFR times_pressured_pct (2026, real).
    try:
        if "pfr" in dir() and pfr is not None and "times_pressured_pct" in getattr(pfr, "columns", []):
            tmp = pfr.copy()
            tmp["pkey"] = tmp.get("pkey") if "pkey" in tmp.columns else tmp.pfr_player_name.map(person_key)
            if "club" not in tmp.columns:
                tmp["club"] = tmp.team.map(team)
            for (club, pk), grp in tmp.groupby(["club", "pkey"]):
                if pk is None:
                    continue
                pct = pd.to_numeric(grp["times_pressured_pct"], errors="coerce").dropna()
                press = pd.to_numeric(grp["times_pressured"], errors="coerce").fillna(0).sum() if "times_pressured" in grp.columns else 0
                if len(pct):
                    # PFR stores the percent on a 0-100 or 0-1 scale; normalize.
                    val = float(pct.mean())
                    if val > 1.5:
                        val = val / 100.0
                    qbs[f"{pk}|{club}"]["qb_press_faced_pct"] = round(val, 4)
                    qbs[f"{pk}|{club}"]["qb_press_faced_n"] = int(press)
                    qbs[f"{pk}|*"].setdefault("qb_press_faced_pct", round(val, 4))
    except Exception as exc:
        missing.append(f"pfr times_pressured_pct: {type(exc).__name__}")

    clean = lambda v: round(v, 4) if isinstance(v, float) else v
    return {
        "season": season,
        "week": week,
        "league": {k: ({kk: clean(vv) for kk, vv in v.items()} if isinstance(v, dict) else v) for k, v in league.items()},
        "defense": dict(defense),
        "quarterbacks": {k: {kk: clean(vv) for kk, vv in v.items()} for k, v in qbs.items()},
        "missing": missing,
        "sources": {
            "blitz": "nflverse ftn_charting n_blitzers > 0, joined to play_by_play dropbacks",
            "pressure": "nflverse pfr_advstats weekly passing times_pressured / dropbacks faced",
            "qb_split": f"2026 pbp qb_hit/sack blended with {prior_year} participation was_pressure; PFR times_pressured_pct for pressure % faced",
        },
    }


def qb_entry(rates: dict, name: str, club: str) -> dict:
    pk = person_key(name)
    if pk is None:
        return {}
    qb = rates.get("quarterbacks") or {}
    out = dict(qb.get(f"{pk}|*") or {})
    out.update(qb.get(f"{pk}|{team(club)}") or {})
    own = out.pop("qb_sack_per_press_2026", None)
    own_n = out.pop("qb_press_2026_n", 0) or 0
    if own is not None and out.get("qb_press_sack") is not None:
        w = own_n / (own_n + 60.0)
        out["qb_press_sack"] = round(w * own + (1 - w) * float(out["qb_press_sack"]), 4)
    elif own is not None:
        lp = ((rates.get("league") or {}).get("press_split") or {}).get("sack")
        if lp is not None:
            w = own_n / (own_n + 60.0)
            out["qb_press_sack"] = round(w * own + (1 - w) * lp, 4)
    return out


def apply(spec: dict, rates: dict, weights: dict | None = None) -> dict:
    """Stamp defense rates on each side, QB splits on each QB, and league values on the spec."""
    if not isinstance(spec, dict) or not rates:
        return {"stamped": 0}
    league = spec.setdefault("league", {})
    lg = rates.get("league") or {}
    for key in ("blitz", "pressure"):
        if lg.get(key) is not None:
            league[key] = lg[key]
    ps, cs = lg.get("press_split_2026") or lg.get("press_split") or {}, lg.get("clean_split_2026") or lg.get("clean_split") or {}
    if not (ps and cs):
        ps, cs = lg.get("press_split") or {}, lg.get("clean_split") or {}
    if ps and cs:
        league["press"] = {"comp": ps.get("comp"), "ypa": ps.get("ypa"), "sack": ps.get("sack"), "scr": ps.get("scr"), "int": ps.get("int")}
        league["clean"] = {"comp": cs.get("comp"), "ypa": cs.get("ypa"), "sack": cs.get("sack"), "scr": cs.get("scr"), "int": cs.get("int")}
    w = weights or {}
    league["w_blitz"] = float(w.get("blitz", 1.0))
    league["w_press"] = float(w.get("pressure_matchup", 1.0))
    league["w_press_qb"] = float(w.get("pressure_qb_split", 1.0))
    league["w_press_parts"] = {k: float(v) for k, v in (w.get("pressure_parts") or {}).items()}
    stamped = 0
    for key in ("away", "home"):
        side = spec.get(key)
        if not isinstance(side, dict):
            continue
        club = team(side.get("team"))
        side.update((rates.get("defense") or {}).get(club) or {})
        for player in side.get("players") or []:
            if str(player.get("pos") or "").upper() != "QB":
                continue
            entry = qb_entry(rates, player.get("name"), club)
            if entry:
                player.update(entry)
                stamped += 1
    return {"stamped": stamped}
