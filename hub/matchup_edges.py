"""Juicy Matchup engine: ranks player-vs-defense matchup edges for the week.

Informational only. It never changes the Bet of the Night, Nick's Notes picks, stake
caps or War Room logic. Every number comes from a file the hub already publishes or
from free nflverse play-by-play. A factor with no data is dropped, never guessed.

Inputs (pwa/data unless noted):
- week-YYYY-WW.json: games (spread, total, lineups with depth + status), players
  (sim means, DK/FD lines, dvp, usage, red-zone shares, injury_status).
- team-stats.json: season defense yards/game and ranks (nflverse pbp).
- locker-room.json: ESPN injury desk items (status, published time, source).
- nflverse play_by_play_{season}.parquet: EPA/dropback, sack rate, EPA/rush and
  non-QB rush yards per carry allowed by each defense (weeks before this one).

Dropped on purpose: man/zone coverage rate and the player's split vs zone. nflverse
pbp_participation (defense_man_zone_type) is not published for 2026, so those are
not shown rather than faked.
"""

from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from pathlib import Path

PBP_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{year}.parquet"
OUT_STATUSES = {"out", "ir", "doubtful", "d", "o", "pup", "suspended", "nfi"}
Q_STATUSES = {"q", "questionable", "limited", "dnp"}
MAIN_STATS = {
    "QB": ("pass_yds", "pass_td", "rush_yds", "completions", "anytime_td"),
    "RB": ("rush_yds", "rush_rec_yds", "rush_att", "receptions", "rec_yds", "anytime_td"),
    "WR": ("rec_yds", "receptions", "rush_rec_yds", "anytime_td"),
    "TE": ("rec_yds", "receptions", "anytime_td"),
}
STAT_LABEL = {
    "pass_yds": "Pass Yds", "pass_td": "Pass TDs", "completions": "Completions", "rush_yds": "Rush Yds",
    "rush_att": "Rush Att", "rec_yds": "Rec Yds", "receptions": "Receptions", "rush_rec_yds": "Rush+Rec Yds",
    "anytime_td": "Anytime TD",
}
SRC_WEEK = "Kong sim week file (ESPN/nflverse rosters, DK/FD lines)"
SRC_DVP = "nflverse weekly player stats (DvP)"
SRC_TS = "nflverse play-by-play (team-stats.json)"
SRC_PBP = "nflverse play-by-play 2026"
SRC_PRESS = "PFR pressures / nflverse dropbacks"
SRC_LINE = "DK/FD game line"


def _status(text) -> str:
    t = str(text or "").strip().lower()
    if not t or t == "active":
        return "active"
    if t in OUT_STATUSES or t.startswith("out") or "injured reserve" in t or t.startswith("doubt"):
        return "out"
    if t in Q_STATUSES or t.startswith("quest") or "limited" in t:
        return "q"
    return "active"


def _clamp(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, x))


def _f(x):
    try:
        if x is None:
            return None
        v = float(x)
        return None if v != v else v
    except (TypeError, ValueError):
        return None


def _pct(x, digits=0):
    return f"{x * 100:.{digits}f}%"


def _odds(p):
    if p is None:
        return ""
    p = int(p)
    return f"+{p}" if p > 0 else str(p)


def _most(n: int) -> str:
    return "the most" if n == 1 else f"{_ord(n)}-most"


def _ord(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _bet_rank(over_rank: int | None, is_under: bool, total: int = 32) -> int | None:
    """Rank from the bet's side: 1st always means best for the bet (1-12 green, 13-22 neutral, 23-32 red)."""
    if not over_rank or over_rank < 1 or over_rank > total:
        return None
    return (total + 1 - over_rank) if is_under else over_rank


def _rank_tier(rank: int | None) -> str | None:
    if rank is None:
        return None
    if rank <= 12:
        return "good"
    if rank <= 22:
        return "mid"
    return "bad"


def _rank_tag(rank: int | None, total: int = 32) -> str:
    if rank is None:
        return ""
    return f"({_ord(rank)} out of {total})"


def _short(name: str) -> str:
    parts = (name or "").split()
    return parts[-1] if len(parts) > 1 and parts[-1] not in ("Jr.", "Jr", "Sr.", "II", "III", "IV") else (parts[-2] if len(parts) > 2 else name)


# ---------- play-by-play defense rates ----------

def pbp_defense(frame, week: int) -> dict:
    """Per defense: season & L3 EPA/dropback, sack rate, EPA/rush, non-QB YPC, pass/rush/QB-rush yds/g allowed."""
    if frame is None or len(frame) == 0:
        return {}
    f = frame
    if "season_type" in f.columns:
        f = f[f["season_type"] == "REG"]
    if "week" in f.columns:
        f = f[f["week"] < week]
    out = {}
    need = {"defteam", "epa"}
    if not need.issubset(f.columns):
        return {}
    passers = set(f["passer_player_id"].dropna().unique()) if "passer_player_id" in f.columns else set()
    drop = f[f.get("qb_dropback", 0) == 1] if "qb_dropback" in f.columns else f.iloc[0:0]
    all_rush = f[(f.get("rush_attempt", 0) == 1)] if "rush_attempt" in f.columns else f.iloc[0:0]
    if len(all_rush) and "qb_kneel" in all_rush.columns:
        all_rush = all_rush[all_rush["qb_kneel"] != 1]
    # Separate QB rushes (scrambles + designed runs by passers) vs non-QB rushes
    if len(all_rush):
        is_scr = (all_rush["qb_scramble"] == 1) if "qb_scramble" in all_rush.columns else False
        is_passer = all_rush["rusher_player_id"].isin(passers) if ("rusher_player_id" in all_rush.columns and passers) else False
        is_qb_rush = is_scr | is_passer
        qb_rush = all_rush[is_qb_rush]
        rush = all_rush[~is_qb_rush]
    else:
        qb_rush = all_rush
        rush = all_rush

    # Games played per defense (and last-3 week sets)
    team_weeks = {}
    if "week" in f.columns:
        for team, grp in f.groupby("defteam"):
            wks = sorted(int(w) for w in grp["week"].dropna().unique())
            if wks:
                team_weeks[team] = wks
                out.setdefault(team, {})["g"] = len(wks)
                out[team]["l3_n"] = min(3, len(wks))

    def _l3_slice(df, team):
        wks = team_weeks.get(team) or []
        if not wks or "week" not in df.columns:
            return df.iloc[0:0]
        last3 = set(wks[-3:])
        return df[df["week"].isin(last3)]

    for team, grp in drop.groupby("defteam"):
        n = len(grp)
        row = out.setdefault(team, {})
        row["dropbacks"] = n
        row["epa_db"] = round(float(grp["epa"].mean()), 3)
        if "sack" in grp.columns:
            row["sack_rate"] = round(float(grp["sack"].fillna(0).mean()), 3)
        g = max(1, row.get("g") or 1)
        if "yards_gained" in grp.columns:
            # Net passing yards per game (dropbacks excluding scrambles)
            pass_only = grp[grp["qb_scramble"] != 1] if "qb_scramble" in grp.columns else grp
            row["pass_ypg"] = round(float(pass_only["yards_gained"].fillna(0).sum()) / g, 1)
        l3 = _l3_slice(grp, team)
        if len(l3):
            row["epa_db_l3"] = round(float(l3["epa"].mean()), 3)
            if "yards_gained" in l3.columns:
                p_l3 = l3[l3["qb_scramble"] != 1] if "qb_scramble" in l3.columns else l3
                row["pass_ypg_l3"] = round(float(p_l3["yards_gained"].fillna(0).sum()) / max(1, row.get("l3_n") or 1), 1)

    for team, grp in all_rush.groupby("defteam"):
        row = out.setdefault(team, {})
        g = max(1, row.get("g") or 1)
        if "yards_gained" in grp.columns:
            row["rush_ypg"] = round(float(grp["yards_gained"].fillna(0).sum()) / g, 1)
            l3 = _l3_slice(grp, team)
            if len(l3):
                row["rush_ypg_l3"] = round(float(l3["yards_gained"].fillna(0).sum()) / max(1, row.get("l3_n") or 1), 1)

    for team, grp in rush.groupby("defteam"):
        row = out.setdefault(team, {})
        row["rushes"] = len(grp)
        row["epa_rush"] = round(float(grp["epa"].mean()), 3)
        if "yards_gained" in grp.columns:
            row["ypc"] = round(float(grp["yards_gained"].fillna(0).mean()), 2)
        l3 = _l3_slice(grp, team)
        if len(l3):
            row["epa_rush_l3"] = round(float(l3["epa"].mean()), 3)
            if "yards_gained" in l3.columns:
                row["ypc_l3"] = round(float(l3["yards_gained"].fillna(0).mean()), 2)

    # QB rushing allowed (scrambles + designed QB runs)
    for team in list(team_weeks.keys()):
        row = out.setdefault(team, {})
        g = max(1, row.get("g") or 1)
        grp = qb_rush[qb_rush["defteam"] == team] if len(qb_rush) else qb_rush
        yds = float(grp["yards_gained"].fillna(0).sum()) if ("yards_gained" in grp.columns and len(grp)) else 0.0
        row["qb_rush_ypg"] = round(yds / g, 1)
        l3 = _l3_slice(grp, team) if len(grp) else grp
        l3_yds = float(l3["yards_gained"].fillna(0).sum()) if ("yards_gained" in l3.columns and len(l3)) else 0.0
        row["qb_rush_ypg_l3"] = round(l3_yds / max(1, row.get("l3_n") or 1), 1)

    for key in ("epa_db", "sack_rate", "epa_rush", "ypc", "qb_rush_ypg"):
        vals = {t: r[key] for t, r in out.items() if t != "_league" and key in r}
        # rank 1 = most generous to the offense (over-side 1st)
        higher_worse = key != "sack_rate"
        order = sorted(vals, key=lambda t: -vals[t] if higher_worse else vals[t])
        for i, t in enumerate(order, 1):
            out[t][key + "_rank"] = i
        if vals:
            out.setdefault("_league", {})[key] = round(sum(vals.values()) / len(vals), 3)
    return out


def load_pbp(root: Path, season: int):
    try:
        from hub.team_stats import _load_pbp
        frame = _load_pbp(root / "data", season)
        if frame is not None and {"qb_dropback", "rush_attempt", "sack", "rusher_player_id"}.issubset(frame.columns):
            return frame
    except Exception:
        pass
    for cache in (root / "data" / "cache" / "http" / f"play_by_play_{season}.parquet",):
        if cache.exists():
            import pandas as pd
            return pd.read_parquet(cache)
    try:
        import pandas as pd
        import requests
        resp = requests.get(PBP_URL.format(year=season), timeout=180)
        resp.raise_for_status()
        cols = ["season_type", "week", "defteam", "posteam", "epa", "qb_dropback", "rush_attempt", "sack",
                "qb_scramble", "qb_kneel", "rusher_player_id", "passer_player_id", "yards_gained"]
        frame = pd.read_parquet(io.BytesIO(resp.content))
        return frame[[c for c in cols if c in frame.columns]]
    except Exception:
        return None


# ---------- injuries ----------

def injury_desk(locker: dict | None) -> dict:
    """name(lower) -> latest ESPN injury-desk item {status, text, when, source}."""
    out = {}
    for team, block in ((locker or {}).get("teams") or {}).items():
        for item in block.get("items") or []:
            if item.get("channel") != "injury" and item.get("kind") not in ("practice", "injury"):
                continue
            name = (item.get("player") or "").strip()
            if not name:
                continue
            key = (name.lower(), team)
            prev = out.get(key)
            if prev and (prev.get("_at") or "") >= (item.get("published_at") or ""):
                continue
            head = item.get("headline") or ""
            status = head.split(":", 1)[1].strip() if ":" in head else (item.get("summary") or "")
            out[key] = {"status": status[:60], "when": item.get("published_ct"), "source": item.get("source") or "ESPN Injuries",
                        "_at": item.get("published_at") or ""}
    return out


def _inj_row(name, pos, status_raw, team, desk, role):
    d = desk.get(((name or "").lower(), team)) or desk.get(((name or "").replace(" Jr", " Jr.").lower(), team))
    status = _status(status_raw)
    text = (d or {}).get("status") or (str(status_raw).upper() if status_raw else "")
    src = f"{d['source']} {d['when']}" if d and d.get("when") else "ESPN roster status in week file"
    return {"name": name, "pos": pos, "team": team, "status": status, "text": text, "source": src, "role": role}


def _starters(group: list[dict], positions: tuple, n: int) -> list[dict]:
    rows = [x for x in group or [] if (x.get("pos") or "").upper() in positions]
    rows.sort(key=lambda x: x.get("depth") if x.get("depth") is not None else 99)
    seen, out = set(), []
    for x in rows:
        key = (x.get("name") or "").replace(".", "").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(x)
        if len(out) >= n:
            break
    return out


def defense_injuries(lineup: dict, team: str, desk: dict) -> dict:
    cb = _starters(lineup.get("cb"), ("CB",), 3)
    s = _starters(lineup.get("lb"), ("S", "SS", "FS"), 2)
    lb = _starters(lineup.get("lb"), ("LB", "MIKE", "WILL", "SAM", "ILB", "OLB"), 2)
    edge = _starters(lineup.get("dl"), ("LEDG", "REDG", "DE", "EDGE", "OLB"), 2)
    dt = _starters(lineup.get("dl"), ("DT", "NT", "DL"), 2)
    def rows(group, role):
        return [_inj_row(x.get("name"), x.get("pos"), x.get("status"), team, desk, role) for x in group
                if _status(x.get("status")) != "active"]
    return {"secondary": rows(cb, "CB starter") + rows(s, "S starter"),
            "front": rows(edge, "Edge starter") + rows(dt, "DT starter") + rows(lb, "LB starter"),
            "rush": rows(edge, "Edge starter")}


def offense_injuries(lineup: dict, team: str, desk: dict, player: dict, team_players: list[dict]) -> dict:
    ol = []
    for slot in ("LT", "LG", "C", "RG", "RT"):
        cands = [x for x in lineup.get("ol") or [] if (x.get("pos") or "").upper() == slot]
        cands.sort(key=lambda x: x.get("depth") if x.get("depth") is not None else 99)
        if cands:
            top = cands[0]
            if _status(top.get("status")) != "active":
                ol.append(_inj_row(top.get("name"), slot, top.get("status"), team, desk, f"{slot} starter"))
    skill = [x for x in lineup.get("players") or [] if x.get("name") != player.get("name")]
    rb_out = [_inj_row(x["name"], "RB", x.get("status"), team, desk, "backfield partner") for x in skill
              if x.get("pos") == "RB" and (x.get("depth") or 0) <= 1 and _status(x.get("status")) == "out"]
    wr_out = [_inj_row(x["name"], x.get("pos"), x.get("status"), team, desk, "pass catcher") for x in skill
              if x.get("pos") in ("WR", "TE") and (x.get("depth") or 0) <= 1 and _status(x.get("status")) == "out"]
    return {"ol": ol, "rb": rb_out, "wr": wr_out}


# ---------- props ----------

def best_over(stat: str, row: dict) -> dict | None:
    books = row.get("books") or {}
    opts = []
    for bk, b in books.items():
        line = _f(b.get("line"))
        price = b.get("over") if stat != "anytime_td" else b.get("yes")
        if line is None or price is None:
            continue
        opts.append((line, -int(price), bk.upper(), int(price)))
    if not opts and _f(row.get("line")) is not None and row.get("over") is not None:
        opts.append((_f(row["line"]), -int(row["over"]), (row.get("book") or "").upper()[:2] or "DK", int(row["over"])))
    if not opts:
        return None
    opts.sort()
    line, _, bk, price = opts[0]
    under = None
    for b in books.values():
        if _f(b.get("line")) == line and b.get("under") is not None:
            under = int(b["under"]) if under is None else max(under, int(b["under"]))
    return {"line": line, "book": bk, "price": price, "under_price": under,
            "other": [{"book": o[2], "line": o[0], "price": o[3]} for o in opts[1:]]}


def pick_prop(p: dict) -> dict | None:
    """The matchup stat first (pass yds / rush yds / rec yds) when its over has an edge;
    otherwise the best over-side prop by sim edge; an UNDER only when no over has one."""
    stats = p.get("stats") or {}
    best = None
    worst = None
    primary = None
    for stat in MAIN_STATS.get(p.get("pos"), ()):
        row = stats.get(stat) or {}
        mean = _f(row.get("mean"))
        quote = best_over(stat, row)
        if mean is None or quote is None:
            continue
        line = quote["line"]
        if stat == "anytime_td":
            implied = 100 / (quote["price"] + 100) if quote["price"] > 0 else -quote["price"] / (-quote["price"] + 100)
            edge = mean - implied
            item = {"stat": stat, "side": "yes", "mean": round(mean, 3), "edge": round(edge, 3), "edge_text": f"sim {_pct(mean)} vs book {_pct(implied)}", **quote}
        else:
            if line <= 0:
                continue
            edge = (mean - line) / max(line, 1.0)
            item = {"stat": stat, "side": "over", "mean": round(mean, 2), "edge": round(edge, 3), "edge_text": f"sim {mean:.1f} vs line {line:g}", **quote}
        if primary is None and stat == MAIN_STATS[p.get("pos")][0]:
            primary = item
        if best is None or item["edge"] > best["edge"]:
            best = item
        if worst is None or item["edge"] < worst["edge"]:
            worst = item
    if primary and primary["edge"] >= 0.0:
        return primary
    if best and best["edge"] > 0:
        return best
    if primary and primary["edge"] < -0.08 and primary.get("under_price") is not None:
        worst = primary
    if worst and worst["edge"] < -0.08 and worst["stat"] != "anytime_td" and worst.get("under_price") is not None:
        worst = dict(worst, side="under", price=worst["under_price"], edge_text=worst["edge_text"] + " (UNDER only)")
        return worst
    if best is not None:
        best = dict(best, no_price_edge=True)
    return best


# ---------- scoring ----------

def build(week: dict, team_stats: dict | None, locker: dict | None, pbp: dict | None, dvp_data: dict | None = None) -> dict:
    season, wk = week.get("season"), week.get("week")
    games = [g for g in week.get("games") or [] if not g.get("completed") and g.get("status_state") in (None, "pre")]
    totals = sorted([(_f(g.get("total")) or 0, g["id"]) for g in games], reverse=True)
    total_rank = {gid: i for i, (_, gid) in enumerate(totals, 1)}
    implied = {}
    for g in games:
        tot, hs = _f(g.get("total")), _f(g.get("home_spread"))
        if tot is None or hs is None:
            continue
        implied[(g["id"], g["home"])] = round((tot - hs) / 2, 1)
        implied[(g["id"], g["away"])] = round((tot + hs) / 2, 1)
    itt_rank = {k: i for i, k in enumerate(sorted(implied, key=lambda k: -implied[k]), 1)}
    tstats = (team_stats or {}).get("teams") or {}
    pbp = pbp or {}
    league = pbp.get("_league") or {}
    desk = injury_desk(locker)
    by_game = {g["id"]: g for g in games}
    players = [p for p in week.get("players") or [] if p.get("game") in by_game]
    team_tgts, team_car = {}, {}
    for p in players:
        team_tgts[p["team"]] = team_tgts.get(p["team"], 0) + (_f(p.get("proj_targets")) or 0)
        team_car[p["team"]] = team_car.get(p["team"], 0) + (_f(p.get("proj_carries")) or 0)
    press = {}
    for g in games:
        for side in ("home", "away"):
            lu = (g.get("lineup") or {}).get(side) or {}
            press[lu.get("team") or g[side]] = _f(lu.get("pressure_rate"))
    lg_press = [v for v in press.values() if v is not None]
    lg_press = sum(lg_press) / len(lg_press) if lg_press else None

    edges = []
    for p in players:
        pos = p.get("pos")
        if pos not in MAIN_STATS:
            continue
        g = by_game[p["game"]]
        team, opp = p["team"], p.get("opp")
        own_status = _status(p.get("injury_status"))
        if own_status == "out" or p.get("usage_flag") == "out":
            continue
        tgt, car = _f(p.get("proj_targets")) or 0, _f(p.get("proj_carries")) or 0
        if pos == "QB" and not (p.get("qb1") or (p.get("depth") == 0)):
            continue
        if (pos == "WR" and tgt < 5.0) or (pos == "TE" and tgt < 4.0):
            continue
        if pos == "RB" and car + tgt < 9.0:
            continue
        prop = pick_prop(p)
        if prop is None:
            continue
        side_key = "home" if g.get("home") == team else "away"
        opp_key = "away" if side_key == "home" else "home"
        lu_own = (g.get("lineup") or {}).get(side_key) or {}
        lu_opp = (g.get("lineup") or {}).get(opp_key) or {}
        dinj = defense_injuries(lu_opp, opp, desk)
        oinj = offense_injuries(lu_own, team, desk, p, players)
        ts_def = (tstats.get(opp) or {}).get("def") or {}
        pd_ = pbp.get(opp) or {}
        dvp = p.get("dvp") or {}
        itt = implied.get((g["id"], team))
        spread_team = None
        hs = _f(g.get("home_spread"))
        if hs is not None:
            spread_team = hs if side_key == "home" else -hs  # negative = favorite
        comps, facts = {}, []

        is_under = (prop.get("side") == "under")
        pstat = prop.get("stat") or ""
        is_rb_rec = (pos == "RB" and pstat in ("rec_yds", "receptions"))
        is_qb_rush = (pos == "QB" and pstat in ("rush_yds", "rush_att"))
        is_run_prop = (pos == "RB" and not is_rb_rec) or is_qb_rush

        def fact(label, value, src, good=None, bet_rank=None):
            row = {"label": label, "value": value, "src": src, "good": good}
            if bet_rank is not None:
                row["bet_rank"] = int(bet_rank)
                row["rank_tier"] = _rank_tier(int(bet_rank))
                if good is None:
                    row["good"] = (int(bet_rank) <= 12)
            facts.append(row)

        # Pick the DvP split that matches BOTH position AND prop stat
        opp_dvp_teams = ((dvp_data or {}).get("teams") or {}).get(opp) or {}
        if is_rb_rec:
            dvp_row = opp_dvp_teams.get("RB_REC") or {}
            dvp_group_lbl = "RB rec yds/g"
            dvp_title = "Defense vs RB receiving"
        elif is_qb_rush:
            dvp_row = None  # handled via PBP QB rushing allowed below
            dvp_group_lbl = "QB rush yds/g"
            dvp_title = "Defense vs QB rushing"
        elif pos == "RB":
            dvp_row = opp_dvp_teams.get("RB_RUSH") or (dvp if dvp.get("group") == "RB_RUSH" else {})
            dvp_group_lbl = "RB rush yds/g"
            dvp_title = "Defense vs RB rushing"
        elif pos == "QB":
            dvp_row = opp_dvp_teams.get("QB_PASS") or (dvp if dvp.get("group") == "QB_PASS" else {})
            dvp_group_lbl = "QB pass yds/g"
            dvp_title = "Defense vs QB passing"
        elif pos == "WR":
            dvp_row = opp_dvp_teams.get("WR_REC") or (dvp if dvp.get("group") == "WR_REC" else {})
            dvp_group_lbl = "WR rec yds/g"
            dvp_title = "Defense vs WR"
        else:
            dvp_row = opp_dvp_teams.get("TE_REC") or (dvp if dvp.get("group") == "TE_REC" else {})
            dvp_group_lbl = "TE rec yds/g"
            dvp_title = "Defense vs TE"

        # Defense vs position / prop type
        if is_qb_rush and pd_.get("qb_rush_ypg") is not None:
            over_rk = pd_.get("qb_rush_ypg_rank")
            brk = _bet_rank(over_rk, is_under)
            lg_qbr = league.get("qb_rush_ypg") or 20.0
            comps["dvp"] = (_clamp((pd_["qb_rush_ypg"] - lg_qbr) / 10.0) * (-1 if is_under else 1), 18)
            l3_s = f" · L3: {pd_['qb_rush_ypg_l3']:.1f}" if pd_.get("qb_rush_ypg_l3") is not None else ""
            fact(dvp_title, f"{opp} allows {pd_['qb_rush_ypg']:.1f} QB rush yds/g{l3_s} {_rank_tag(brk)}", SRC_PBP, brk is not None and brk <= 12, bet_rank=brk)
        elif dvp_row and (dvp_row.get("ypg") is not None):
            mult = _f(dvp_row.get("mult_yds") if "mult_yds" in dvp_row else dvp_row.get("mult")) or 1.0
            over_rk = int(dvp_row.get("rank") or 0) or None
            brk = _bet_rank(over_rk, is_under)
            comps["dvp"] = (_clamp((mult - 1) / 0.12) * (-1 if is_under else 1), 18)
            fact(dvp_title, f"{opp} allows {dvp_row.get('ypg')} {dvp_group_lbl} {_rank_tag(brk)}", SRC_DVP, brk is not None and brk <= 12, bet_rank=brk)

        # Team defense ranks (team-stats rank 1 = fewest allowed, so over_rank = 33 - rk)
        if is_run_prop:
            rk = ts_def.get("rush_ypg_rank")
            if rk:
                over_rk = 33 - int(rk)
                brk = _bet_rank(over_rk, is_under)
                comps["unit"] = (_clamp((int(rk) - 16.5) / 15.5) * (-1 if is_under else 1), 8)
                l3_s = f" · L3: {pd_['rush_ypg_l3']:.1f}" if pd_.get("rush_ypg_l3") is not None else ""
                fact("Run D (all rushers)", f"{ts_def.get('rush_ypg')} total rush yds/g allowed{l3_s} {_rank_tag(brk)}", SRC_TS, brk is not None and brk <= 12, bet_rank=brk)
            if not is_qb_rush and pd_.get("ypc") is not None:
                lyp = league.get("ypc") or 4.3
                over_rk = pd_.get("ypc_rank")
                brk = _bet_rank(over_rk, is_under)
                comps["epa"] = (_clamp(((pd_["ypc"] - lyp) / 0.6) * 0.5 + ((pd_.get("epa_rush", 0) - league.get("epa_rush", 0)) / 0.08) * 0.5) * (-1 if is_under else 1), 10)
                l3_s = f" · L3: {pd_['ypc_l3']:.2f} YPC" if pd_.get("ypc_l3") is not None else ""
                fact("Rush efficiency allowed", f"{pd_['ypc']} YPC (non-QB rushes), EPA/rush {pd_.get('epa_rush'):+.3f}{l3_s} {_rank_tag(brk)}", SRC_PBP, brk is not None and brk <= 12, bet_rank=brk)
        else:
            rk = ts_def.get("pass_ypg_rank")
            if rk:
                over_rk = 33 - int(rk)
                brk = _bet_rank(over_rk, is_under)
                comps["unit"] = (_clamp((int(rk) - 16.5) / 15.5) * (-1 if is_under else 1), 8)
                l3_s = f" · L3: {pd_['pass_ypg_l3']:.1f}" if pd_.get("pass_ypg_l3") is not None else ""
                fact("Pass D", f"{ts_def.get('pass_ypg')} pass yds/g allowed{l3_s} {_rank_tag(brk)}", SRC_TS, brk is not None and brk <= 12, bet_rank=brk)
            if pd_.get("epa_db") is not None:
                over_rk = pd_.get("epa_db_rank")
                brk = _bet_rank(over_rk, is_under)
                comps["epa"] = (_clamp((pd_["epa_db"] - league.get("epa_db", 0)) / 0.12) * (-1 if is_under else 1), 10)
                l3_s = f" · L3: {pd_['epa_db_l3']:+.3f}" if pd_.get("epa_db_l3") is not None else ""
                fact("EPA/dropback allowed", f"{pd_['epa_db']:+.3f}{l3_s} {_rank_tag(brk)}", SRC_PBP, brk is not None and brk <= 12, bet_rank=brk)
        if pos == "QB" and not is_qb_rush:
            pr = press.get(opp)
            if pr is not None and lg_press:
                comps["press"] = (_clamp((lg_press - pr) / 0.06) * (-1 if is_under else 1), 10)
                fact("Pass rush", f"{opp} pressure rate {_pct(pr, 1)} (league {_pct(lg_press, 1)})", SRC_PRESS, (pr > lg_press) if is_under else (pr < lg_press))
            if pd_.get("sack_rate") is not None:
                over_rk = pd_.get("sack_rate_rank")
                brk = _bet_rank(over_rk, is_under)
                fact("Sack rate", f"{_pct(pd_['sack_rate'], 1)} of dropbacks {_rank_tag(brk)}", SRC_PBP, brk is not None and brk <= 12, bet_rank=brk)

        # Player Season vs Last 3 games (Fix #4)
        p_l3_bits = []
        s_snap, l3_snap = _f(p.get("snap_pct_szn")), _f(p.get("snap_pct_l3"))
        if s_snap is not None and l3_snap is not None:
            p_l3_bits.append(f"Snaps: {_pct(s_snap)} szn / {_pct(l3_snap)} L3")
        if pos == "RB":
            rc = _f(p.get("role_carries"))
            rt = _f(p.get("role_targets"))
            if rc is not None:
                p_l3_bits.append(f"Carries: {car:.1f} proj / {rc:.1f} L3")
            if rt is not None and (is_rb_rec or rt >= 1.5):
                p_l3_bits.append(f"Targets: {tgt:.1f} proj / {rt:.1f} L3")
        elif pos in ("WR", "TE"):
            rt = _f(p.get("role_targets"))
            if rt is not None:
                p_l3_bits.append(f"Targets: {tgt:.1f} proj / {rt:.1f} L3")
        elif pos == "QB":
            tr = p.get("trend") or {}
            cpoe = tr.get("cpoe") or {}
            air = tr.get("air") or {}
            if cpoe.get("szn") is not None and cpoe.get("l3") is not None:
                p_l3_bits.append(f"CPOE: {cpoe['szn']:+.1f}% szn / {cpoe['l3']:+.1f}% L3")
            if air.get("szn") is not None and air.get("l3") is not None:
                p_l3_bits.append(f"Air yds: {air['szn']:.1f} szn / {air['l3']:.1f} L3")
        if p_l3_bits:
            fact("Player form (Season vs L3)", " · ".join(p_l3_bits), SRC_WEEK, None)
        # Opponent injuries relevant to the matchup
        rel = dinj["front"] if is_run_prop else (dinj["secondary"] + (dinj["rush"] if pos == "QB" else []))
        n_out = sum(1 for x in rel if x["status"] == "out")
        n_q = sum(1 for x in rel if x["status"] == "q")
        if rel:
            comps["opp_inj"] = (_clamp(n_out * 0.35 + n_q * 0.12), 14)
        # Game environment
        if itt is not None:
            comps["itt"] = (_clamp((itt - 22.5) / 7), 14)
            fact("Game", f"O/U {g.get('total')} ({_ord(total_rank[g['id']])}-highest of {len(totals)}) · {team} implied {itt} ({_ord(itt_rank[(g['id'], team)])} of {len(itt_rank)})", SRC_LINE, itt >= 23)
        if spread_team is not None and pos == "RB":
            comps["script"] = (_clamp(-spread_team / 8), 8)
            fact("Game script", f"{team} {'favored by' if spread_team < 0 else 'getting'} {abs(spread_team):g} — {'run-heavy lean' if spread_team < 0 else 'trailing script risk'}", SRC_LINE, spread_team < 0)
        # Usage
        if pos in ("WR", "TE"):
            share = tgt / team_tgts[team] if team_tgts.get(team) else None
            if share:
                comps["vol"] = (_clamp((share - 0.17) / 0.09), 18)
                rt = (p.get("splits") or {}).get("routes") or {}
                extra = f" · {rt.get('tprr'):.2f} TPRR, {rt.get('yprr'):.2f} YPRR" if rt.get("tprr") and rt.get("yprr") else ""
                fact("Usage", f"{tgt:.1f} proj targets ({_pct(share)} team share){extra}", SRC_WEEK, share >= 0.2)
            if p.get("rz_tgt_share") is not None:
                comps["rz"] = (_clamp((_f(p["rz_tgt_share"]) - 0.12) / 0.12), 8)
                fact("Red zone", f"{_pct(_f(p['rz_tgt_share']))} RZ target share ({p.get('rz_tgt')} RZ tgts), GL share {_pct(_f(p.get('gl_tgt_share') or 0))}", SRC_WEEK, _f(p["rz_tgt_share"]) >= 0.18)
        elif pos == "RB":
            share = car / team_car[team] if team_car.get(team) else None
            tshare = tgt / team_tgts[team] if team_tgts.get(team) else None
            if share:
                comps["vol"] = (_clamp((share - 0.5) / 0.2 + ((tshare or 0) - 0.08) / 0.1 * 0.3), 18)
                fact("Usage", f"{car:.1f} proj carries ({_pct(share)} rush share) · {tgt:.1f} targets ({_pct(tshare or 0)})", SRC_WEEK, share >= 0.55)
            if p.get("rz_car_share") is not None:
                comps["rz"] = (_clamp((_f(p["rz_car_share"]) - 0.35) / 0.25), 10)
                fact("Red zone", f"{_pct(_f(p['rz_car_share']))} RZ carries ({p.get('rz_car')}), {_pct(_f(p.get('gl_car_share') or 0))} goal-line ({p.get('gl_car')})", SRC_WEEK, _f(p["rz_car_share"]) >= 0.45)
        elif pos == "QB":
            rush = _f(((p.get("stats") or {}).get("rush_yds") or {}).get("mean"))
            if rush is not None:
                comps["vol"] = (_clamp((rush - 15) / 15), 8)
                fact("Rushing upside", f"{car:.1f} proj carries, sim {rush:.1f} rush yds, {_pct(_f(p.get('rz_car_share') or 0))} team RZ carries", SRC_WEEK, rush >= 20)
            if p.get("ngs_cpoe") is not None:
                fact("Form", f"CPOE {_f(p['ngs_cpoe']):+.1f} season, {_f(p.get('ngs_cpoe_l3') or 0):+.1f} last 3", "NFL Next Gen Stats", None)
        td = _f(((p.get("stats") or {}).get("anytime_td") or {}).get("mean"))
        if td is not None and pos != "QB":
            fact("TD rate", f"sim anytime TD {_pct(td)}", SRC_WEEK, td >= 0.4)
        vs = ((p.get("splits") or {}).get("vs_opp") or {})
        if vs.get("games"):
            fact("Vs " + opp, vs.get("line"), "nflverse game logs", None)
        # Supporting cast injuries
        cast = []
        if pos in ("QB", "RB"):
            cast += oinj["ol"]
            if oinj["ol"]:
                comps["ol"] = (-_clamp(len([x for x in oinj["ol"] if x["status"] == "out"]) * 0.35), 8)
        if pos == "RB" and oinj["rb"]:
            cast += oinj["rb"]
            comps["partner"] = (_clamp(len(oinj["rb"]) * 0.6), 8)
        if pos in ("WR", "TE") and oinj["wr"]:
            cast += oinj["wr"]
            comps["vacuum"] = (_clamp(len(oinj["wr"]) * 0.4), 6)
        if pos == "QB" and oinj["wr"]:
            cast += oinj["wr"]
            comps["weapons"] = (-_clamp(len(oinj["wr"]) * 0.35), 6)
        # Prop edge
        comps["sim"] = (_clamp(prop["edge"] / (0.15 if prop["stat"] != "anytime_td" else 0.08)) * (1 if prop["side"] != "under" else -1), 8)
        # Own status
        own = None
        if own_status == "q":
            own = _inj_row(p["name"], pos, p.get("injury_status"), team, desk, "self")
            own["note"] = (p.get("injury_note") or "")[:140]
            comps["self"] = (-1.0, 12)
        raw = sum(v * w for v, w in comps.values())
        wsum = sum(w for _, w in comps.values()) or 1
        score = 50 + 50 * raw / wsum * 1.2
        if prop["side"] == "under":
            score -= 15  # Nick plays overs; an under-only spot never leads the list
        score = round(_clamp(score, 0, 99), 1)
        injuries = ([dict(own, side="player")] if own else []) + [dict(x, side="opponent") for x in rel] + [dict(x, side="own cast") for x in cast]
        edges.append({
            "id": f"{p['name']}|{prop['stat']}", "player": p["name"], "team": team, "opp": opp, "pos": pos,
            "game": g["id"], "kickoff_ct": g.get("kickoff_ct"), "day": g.get("day"), "espn_id": p.get("espn_id"),
            "score": score, "prop": {**prop, "label": STAT_LABEL.get(prop["stat"], prop["stat"])},
            "under_only": prop["side"] == "under", "factors": facts, "injuries": injuries,
            "flag": "QUESTIONABLE — confirm he plays" if own else None,
            "components": {k: round(v * w, 2) for k, (v, w) in comps.items()},
        })
    edges.sort(key=lambda e: -e["score"])
    # keep one card per player, best score
    seen, ranked = set(), []
    for e in edges:
        if e["player"] in seen:
            continue
        seen.add(e["player"])
        ranked.append(e)
    for i, e in enumerate(ranked, 1):
        e["rank"] = i
        e["why"] = why(e)
    return {
        "season": season, "week": wk, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "week_generated_at": week.get("generated_at"), "injuries_updated_ct": (locker or {}).get("updated_ct"),
        "informational": True,
        "note": "Informational. Does not change the Bet of the Night, Nick's Notes, stake caps or War Room.",
        "games": [{"id": g["id"], "away": g["away"], "home": g["home"], "kickoff_ct": g.get("kickoff_ct"), "day": g.get("day"),
                   "total": g.get("total"), "spread_label": g.get("spread_label"),
                   "roof": g.get("roof"), "wind_mph": g.get("wind_mph"),
                   "weather": ({k: v for k, v in g["weather"].items() if k != "hours"} if isinstance(g.get("weather"), dict) else g.get("weather"))}
                  for g in sorted(games, key=lambda g: g.get("kickoff") or "")],
        "edges": ranked[:80],
        "sources": {
            "props_usage_redzone_sim": SRC_WEEK,
            "defense_vs_position": SRC_DVP + " — opponent-adjusted multiplier and yds/g rank",
            "team_defense": SRC_TS,
            "epa_sack_ypc": SRC_PBP + " (weeks before this one)" + ("" if pbp else " — not loaded this run, factor dropped"),
            "pressure_rate": SRC_PRESS,
            "injuries": "ESPN injury desk via locker-room.json (status + time), ESPN roster/depth status in the week file",
            "game_lines": "DK/FD spread and total in the week file",
            "dropped": "Man/zone coverage rate and player-vs-zone splits: nflverse pbp_participation is not published for 2026, so they are not shown.",
        },
    }


def _sim_text(prop: dict) -> str:
    if prop["stat"] == "anytime_td":
        return f"the sim scores him {_pct(prop['mean'])} of the time"
    return f"the sim spits out {prop['mean']:.1f} on a {prop['line']:g} line"


def why(e: dict) -> str:
    """One or two punchy sentences built only from the card's own numbers."""
    p, opp, pos, prop = _short(e["player"]), e["opp"], e["pos"], e["prop"]
    c = e["components"]
    bits = []
    opp_out = [x for x in e["injuries"] if x["side"] == "opponent" and x["status"] == "out"]
    fmap = {f["label"]: f["value"] for f in e["factors"]}
    top = sorted(((v, k) for k, v in c.items() if v > 0), reverse=True)[:3]
    for _, k in top:
        if k == "opp_inj" and opp_out:
            names = ", ".join(_short(x["name"]) for x in opp_out[:2])
            unit = "front" if pos == "RB" else "secondary"
            bits.append(f"{opp}'s {unit} is down {len(opp_out)} starter{'s' if len(opp_out) > 1 else ''} ({names})")
        elif k == "dvp" and ("Defense vs " + pos) in fmap:
            bits.append(fmap["Defense vs " + pos].replace(" (", ", ").replace(" of 32)", " in the league").replace("the most in the league", "the most in the league"))
        elif k == "itt" and "Game" in fmap:
            bits.append(f"{e['team']} is implied for {fmap['Game'].split('implied ')[1].split(' (')[0]} pts")
        elif k == "vol" and "Usage" in fmap:
            bits.append(fmap["Usage"].split(" · ")[0])
        elif k == "rz" and "Red zone" in fmap:
            bits.append(fmap["Red zone"].split(",")[0])
        elif k == "epa":
            key = "Rush efficiency allowed" if pos == "RB" else "EPA/dropback allowed"
            if key in fmap:
                bits.append(f"{opp} bleeds {fmap[key].split(' (')[0]}" if pos == "RB" else f"{opp} gives up {fmap[key].split(' (')[0]} EPA per dropback")
        elif k == "press" and "Pass rush" in fmap:
            bits.append(f"{opp} barely gets home ({fmap['Pass rush'].split('rate ')[1].split(' (')[0]} pressure)")
        elif k == "script":
            bits.append(f"{e['team']} is favored and leans on the run")
        elif k == "partner":
            bits.append("his backfield partner is out")
        elif k == "vacuum":
            bits.append("a top pass catcher is out and the looks funnel to him")
        elif k == "sim":
            bits.append(_sim_text(prop))
    if not bits:
        bits.append(_sim_text(prop))
    if prop["stat"] == "anytime_td":
        play = f"{p} anytime TD at {_odds(prop['price'])}"
    else:
        play = f"{p} {'UNDER' if e['under_only'] else 'over'} {prop['line']:g} {prop['label'].lower()}"
    s1 = "; ".join(bits[:2]).rstrip(".") + "."
    s1 = s1[0].upper() + s1[1:]
    if e["under_only"]:
        return f"{s1} UNDER ONLY: {play}. The matchup is soft but the volume is not there."
    if prop.get("no_price_edge"):
        return f"{s1} The matchup is juicy but the book priced it in ({prop['edge_text']}). Watch {play}; play it only at a better number."
    return f"{s1} {play} hits."


def publish(root: Path) -> dict:
    root = Path(root)
    pdata = root / "pwa" / "data"
    latest = json.loads((pdata / "latest.json").read_text())
    week = json.loads((pdata / latest["file"]).read_text())
    def opt(name):
        try:
            return json.loads((pdata / name).read_text())
        except Exception:
            return None
    frame = load_pbp(root, int(week["season"]))
    pbp = pbp_defense(frame, int(week["week"])) if frame is not None else {}
    out = build(week, opt("team-stats.json"), opt("locker-room.json"), pbp, opt("dvp.json"))
    (pdata / "matchups.json").write_text(json.dumps(out, separators=(",", ":"), default=str))
    return {"edges": len(out["edges"]), "pbp_teams": len([k for k in pbp if not k.startswith("_")]), "week": out["week"]}


if __name__ == "__main__":
    import sys
    print(json.dumps(publish(Path(sys.argv[1] if len(sys.argv) > 1 else "."))))
