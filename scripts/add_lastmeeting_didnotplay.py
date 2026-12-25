#!/usr/bin/env python3
"""Add 'did_not_play' to data/lastmeeting.json (Nick, 12/25).

For each past meeting, per team:
- players on the nflverse weekly roster with status INA (game-day inactives), plus
- players on that week's nflverse injury report (Out/Doubtful/Questionable) whose
  nflverse snap-count row for that game is missing or totals 0 snaps.
Position: specific position from the roster depth_chart_position (CB, SS, G...),
falling back to the depth chart / injury report; never a DB/DL/OL group if a
specific one exists.
Subbed by: only when the missing player was the top available player at one of his
depth-chart spots (latest nflverse depth chart before kickoff). The sub is the next
player down that spot who played offensive/defensive snaps in the game. Otherwise "—".
"""
import csv, json, sys, datetime
from collections import defaultdict

BASE = sys.argv[1] if len(sys.argv) > 1 else "."
SRC = sys.argv[2]
OUT = sys.argv[3]
ALIAS = {"LAR": "LA", "WSH": "WAS"}
HUB = {"LA": "LAR", "WAS": "WSH"}

def rows(p):
    return list(csv.DictReader(open(p, newline="", encoding="utf-8")))

def f(x):
    try:
        return float(x or 0)
    except Exception:
        return 0.0

games = {r["game_id"]: r for r in rows(f"{BASE}/games.csv")}
rost, inj, snaps, depth = {}, {}, {}, {}
for s in ("2025", "2026"):
    rost[s] = rows(f"{BASE}/nv/roster_weekly_{s}.csv")
    inj[s] = rows(f"{BASE}/nv/injuries_{s}.csv")
    snaps[s] = rows(f"{BASE}/nv/snap_counts_{s}.csv")
    depth[s] = rows(f"{BASE}/nv/depth_charts_{s}.csv")

SPECIFIC_FALLBACK = {"DB": "DB", "DL": "DL", "OL": "OL", "LB": "LB"}

def build(meeting):
    gid = meeting["nflverse_game_id"]
    g = games[gid]
    s, w = g["season"], g["week"]
    kick = meeting["date_utc"]
    teams = [g["away_team"], g["home_team"]]
    # snaps
    snap_by = {}
    for r in snaps[s]:
        if r["game_id"] == gid or (g["pfr"] and r["pfr_game_id"] == g["pfr"]):
            snap_by[(r["team"], r["pfr_player_id"])] = r
    def snaps_od(team, pfr):
        r = snap_by.get((team, pfr))
        if not r:
            return 0.0
        return f(r["offense_snaps"]) + f(r["defense_snaps"])
    def snaps_all(team, pfr):
        r = snap_by.get((team, pfr))
        if not r:
            return 0.0
        return f(r["offense_snaps"]) + f(r["defense_snaps"]) + f(r["st_snaps"])
    # roster
    wk_rost = [r for r in rost[s] if r["week"] == w and r["team"] in teams]
    by_gsis = {(r["team"], r["gsis_id"]): r for r in wk_rost}
    by_pfr = {(r["team"], r["pfr_id"]): r for r in wk_rost}
    # depth chart: latest snapshot strictly before kickoff
    dteams = set(teams)
    dts = sorted({r["dt"] for r in depth[s] if r["team"] in dteams and r["dt"] < kick})
    dsnap = dts[-1] if dts else None
    dc = [r for r in depth[s] if r["team"] in dteams and r["dt"] == dsnap and r["pos_grp"] != "Special Teams"]
    dc_by_player = defaultdict(list)
    slots = defaultdict(list)
    for r in dc:
        dc_by_player[(r["team"], r["gsis_id"])].append(r)
        slots[(r["team"], r["pos_grp"], r["pos_abb"])].append(r)
    for k in slots:
        slots[k].sort(key=lambda r: int(r["pos_rank"] or 99))

    out = {}
    dbg = []
    for t in teams:
        missing = {}
        for r in wk_rost:
            if r["team"] == t and r["status"] == "INA":
                missing[r["gsis_id"]] = {"roster": r, "why": "inactive"}
        for r in inj[s]:
            if r["week"] == w and r["team"] == t and r["report_status"] in ("Out", "Doubtful", "Questionable"):
                rr = by_gsis.get((t, r["gsis_id"]))
                if rr is None:
                    continue
                if snaps_all(t, rr["pfr_id"]) == 0:
                    missing.setdefault(r["gsis_id"], {"roster": rr, "why": "injury report, 0 snaps"})
                    missing[r["gsis_id"]]["inj_pos"] = r["position"]
        # gsis of players who did not play (for de-facto starter test)
        didnt = set(missing.keys())
        for r in wk_rost:
            if r["team"] == t and r["status"] in ("RES",):
                didnt.add(r["gsis_id"])
        lst = []
        for gsis, info in missing.items():
            rr = info["roster"]
            pos = rr.get("depth_chart_position") or ""
            if pos in ("", "DB", "DL", "OL", "LB"):
                d = dc_by_player.get((t, gsis))
                if d:
                    pos = d[0]["pos_abb"]
                elif info.get("inj_pos"):
                    pos = info["inj_pos"]
                else:
                    pos = pos or rr.get("position") or ""
            sub = None
            notes = []
            for e in dc_by_player.get((t, gsis), []):
                slot = slots[(t, e["pos_grp"], e["pos_abb"])]
                rank = int(e["pos_rank"] or 99)
                ahead = [x for x in slot if int(x["pos_rank"] or 99) < rank]
                def played(x):
                    r2 = by_gsis.get((t, x["gsis_id"]))
                    return r2 is not None and snaps_od(t, r2["pfr_id"]) > 0
                ahead_out = all((x["gsis_id"] in didnt) or not played(x) for x in ahead)
                if not ahead_out:
                    notes.append(f"{e['pos_abb']}#{rank}: starter ahead played")
                    continue
                cand = None
                for x in slot:
                    if int(x["pos_rank"] or 99) <= rank or x["gsis_id"] == gsis:
                        continue
                    if played(x):
                        cand = x
                        break
                if cand:
                    r2 = by_gsis.get((t, cand["gsis_id"]))
                    sub = {"name": cand["player_name"], "snaps": int(snaps_od(t, r2["pfr_id"])), "spot": e["pos_abb"]}
                    break
                notes.append(f"{e['pos_abb']}#{rank}: no one below played")
            lst.append({
                "name": rr["full_name"],
                "pos": pos,
                "sub": sub["name"] if sub else None,
                "_dbg": (sub["spot"] + " -> " + str(sub["snaps"]) if sub else "; ".join(notes) or "not on depth chart"),
            })
        lst.sort(key=lambda x: (x["pos"], x["name"]))
        out[HUB.get(t, t)] = lst
    return out, dsnap

lm = json.load(open(SRC))
for k, v in lm["games"].items():
    if not v.get("found"):
        continue
    dnp, dsnap = build(v["meeting"])
    v["meeting"]["did_not_play"] = dnp
    v["meeting"]["did_not_play_depth_chart"] = dsnap
    src = v["meeting"].setdefault("sources", {})
    src["did_not_play"] = "nflverse weekly rosters (INA), injury report + snap counts (0 snaps), depth charts (sub)"
    print("=====", k, "depth chart", dsnap)
    for t, lst in dnp.items():
        for x in lst:
            print(f"   {t:4} {x['pos']:4} {x['name']:26} sub: {x['sub'] or '—':24} [{x['_dbg']}]")
lm["did_not_play_note"] = "Didn't Play = game-day inactives plus injury-report players with 0 snaps. Subbed by = next player on the depth chart at that spot who played snaps, only when the missing player was the top available player there."
for v in lm["games"].values():
    if v.get("found"):
        for lst in v["meeting"]["did_not_play"].values():
            for x in lst:
                x.pop("_dbg", None)
json.dump(lm, open(OUT, "w"), indent=1, ensure_ascii=False)
