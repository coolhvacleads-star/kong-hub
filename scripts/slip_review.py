#!/usr/bin/env python3
"""Slip postmortems: grade Nick's real slips after the games are final and explain every leg.

Analysis only. Nothing here touches picks, BOTN, Nick's Notes, stakes or the War Room.

Inputs
  data/nick_slips.json                 Nick's logged slips (Kong adds each slip Nick sends)
  pwa/data/pick-archive-2026-wNN.json  last pre-kick capture of the board: closing main lines/prices + sim means
  pwa/data/line-history.json           optional line/price history (current week)
  free sources: ESPN game summaries (box score, score, plays), nflverse snap counts, nflverse play-by-play
  (weather, roof, TD scorers, play counts), nflverse weekly player stats (season usage baseline).

Outputs
  pwa/data/slip_reviews.json           what the Slips tab shows, and what the War Room learning loop can read
  data/slip_reviews.json               committed copy (the publish overlays it onto pwa/data)
  data/slip_lessons.json               compact lessons feed for hub/war_learning.py (learn-upgrade branch)

Usage
  python3 scripts/slip_review.py                      # uses pwa/data from the repo/live copy
  python3 scripts/slip_review.py --hub-data DIR       # DIR holds pick archives (e.g. a gh-pages checkout)
  python3 scripts/slip_review.py --offline            # only use files already in --cache
Never invents a stat: a leg whose game is not final, or whose player cannot be matched, stays "pending"/"ungraded".
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import re
import sys
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ESPN = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/"
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download/"
TEAM_FIX = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}

MARKET_LABEL = {
    "rec_yds": "rec yds", "receptions": "receptions", "rush_yds": "rush yds", "rush_att": "carries",
    "pass_yds": "pass yds", "pass_td": "pass TDs", "completions": "completions", "pass_att": "pass att",
    "anytime_td": "anytime TD", "rush_rec_yds": "rush+rec yds", "interceptions": "INTs",
}
# Main-line market in the hub archive that matches each slip market (for the closing line).
CLOSE_MARKET = {"rec_yds": "rec_yds", "receptions": "receptions", "rush_yds": "rush_yds", "rush_att": "rush_att",
                "pass_yds": "pass_yds", "pass_td": "pass_td", "completions": "completions", "anytime_td": "anytime_td"}


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    s = s.lower().replace(".", "").replace("'", "").replace("-", " ")
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def team(t: str) -> str:
    t = str(t or "").upper()
    return TEAM_FIX.get(t, t)


def fetch(url: str, cache: Path, name: str, offline: bool) -> bytes | None:
    path = cache / name
    if offline:
        return path.read_bytes() if path.exists() else None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "kong-hub-slip-review"})
        with urllib.request.urlopen(req, timeout=60) as res:
            blob = res.read()
        cache.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
        return blob
    except Exception as exc:  # fall back to a cached copy, never to invented data
        print(f"fetch failed {url}: {type(exc).__name__}", file=sys.stderr)
        return path.read_bytes() if path.exists() else None


def american_to_dec(p):
    if p is None:
        return None
    p = float(p)
    return 1 + (p / 100 if p > 0 else 100 / -p)


def implied(p):
    if p is None:
        return None
    p = float(p)
    return 100 / (p + 100) if p > 0 else -p / (-p + 100)


def fmt_price(p):
    return "—" if p is None else (f"+{int(p)}" if p > 0 else str(int(p)))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- data loading

class Sources:
    def __init__(self, season: int, cache: Path, offline: bool):
        self.season, self.cache, self.offline = season, cache, offline
        self.games: dict[str, dict] = {}
        self.notes: list[str] = []
        self._snaps = None
        self._pbp = None
        self._stats = None

    def csv_rows(self, blob: bytes | None):
        if not blob:
            return []
        return list(csv.DictReader(io.StringIO(blob.decode("utf-8", "replace"))))

    def snaps(self):
        if self._snaps is None:
            self._snaps = self.csv_rows(fetch(NFLVERSE + f"snap_counts/snap_counts_{self.season}.csv", self.cache,
                                              f"snap_counts_{self.season}.csv", self.offline))
            if not self._snaps:
                self.notes.append("nflverse snap counts unavailable")
        return self._snaps

    def stats(self):
        if self._stats is None:
            self._stats = self.csv_rows(fetch(NFLVERSE + f"stats_player/stats_player_week_{self.season}.csv", self.cache,
                                              f"stats_player_week_{self.season}.csv", self.offline))
            if not self._stats:
                self.notes.append("nflverse weekly player stats unavailable")
        return self._stats

    def pbp(self):
        if self._pbp is None:
            blob = fetch(NFLVERSE + f"pbp/play_by_play_{self.season}.csv.gz", self.cache,
                         f"play_by_play_{self.season}.csv.gz", self.offline)
            try:
                self._pbp = self.csv_rows(gzip.decompress(blob)) if blob else []
            except Exception:
                self._pbp = []
            if not self._pbp:
                self.notes.append("nflverse play-by-play unavailable (weather/TD scorers limited)")
        return self._pbp

    def scoreboard(self, date: str):
        blob = fetch(ESPN + "scoreboard?dates=" + date.replace("-", ""), self.cache, f"sb_{date}.json", self.offline)
        return json.loads(blob) if blob else {"events": []}

    def game(self, date: str, key: str):
        """Final ESPN summary for AWAY@HOME on date, plus team/player stat tables."""
        if key in self.games:
            return self.games[key]
        away, home = [team(x) for x in key.split("@")]
        gid = None
        for ev in self.scoreboard(date).get("events", []):
            comp = ev["competitions"][0]
            sides = {c["homeAway"]: team(c["team"]["abbreviation"]) for c in comp["competitors"]}
            if sides.get("away") == away and sides.get("home") == home:
                gid = ev["id"]
                break
        info = {"key": key, "away": away, "home": home, "id": gid, "final": False}
        if gid:
            blob = fetch(ESPN + "summary?event=" + gid, self.cache, f"espn_{gid}.json", self.offline)
            if blob:
                d = json.loads(blob)
                comp = d["header"]["competitions"][0]
                st = comp["status"]["type"]
                info["final"] = st.get("name") == "STATUS_FINAL" or bool(st.get("completed"))
                info["status"] = st.get("name")
                info["kick_utc"] = comp.get("date")
                for c in comp["competitors"]:
                    info[c["homeAway"] + "_score"] = int(num(c.get("score")) or 0)
                info["venue"] = d.get("gameInfo", {}).get("venue", {}).get("fullName")
                info["players"] = {}
                info["teams"] = {}
                for t in d.get("boxscore", {}).get("teams", []):
                    ab = team(t["team"]["abbreviation"])
                    info["teams"][ab] = {s["name"]: s.get("displayValue") for s in t.get("statistics", [])}
                for t in d.get("boxscore", {}).get("players", []):
                    ab = team(t["team"]["abbreviation"])
                    for cat in t.get("statistics", []):
                        labels = cat.get("labels") or cat.get("names") or []
                        for a in cat.get("athletes", []):
                            nm = a["athlete"]["displayName"]
                            row = info["players"].setdefault(norm(nm), {"name": nm, "team": ab, "cats": {}})
                            row["cats"][cat["name"]] = dict(zip(labels, a.get("stats", [])))
                info["injuries"] = {team(x["team"]["abbreviation"]): [(i["athlete"]["displayName"], i.get("status"))
                                    for i in x.get("injuries", [])] for x in d.get("injuries", [])}
                info["drives"] = d.get("drives", {})
        self.games[key] = info
        return info


# ---------------------------------------------------------------- stat extraction

def player_stats(game: dict, player: str):
    """Box-score line for a player. Returns None if the game has no data at all."""
    if not game.get("players") and not game.get("final"):
        return None
    row = game["players"].get(norm(player))
    if row is None:  # loose match: same last name + first initial
        want = norm(player).split()
        cands = [r for k, r in game["players"].items() if k.split()[-1:] == want[-1:] and k[:1] == want[0][:1]]
        row = cands[0] if len(cands) == 1 else None
    out = {"found": row is not None, "name": row["name"] if row else player, "team": row["team"] if row else None}
    cats = row["cats"] if row else {}
    pas, rus, rec = cats.get("passing", {}), cats.get("rushing", {}), cats.get("receiving", {})
    g = lambda d, k: num(d.get(k)) or 0.0
    out.update({
        "pass_yds": g(pas, "YDS"), "pass_td": g(pas, "TD"), "interceptions": g(pas, "INT"),
        "completions": num(str(pas.get("C/ATT", "0/0")).split("/")[0]) or 0.0,
        "pass_att": num((str(pas.get("C/ATT", "0/0")).split("/") + ["0"])[1]) or 0.0,
        "rush_att": g(rus, "CAR"), "rush_yds": g(rus, "YDS"), "rush_td": g(rus, "TD"),
        "receptions": g(rec, "REC"), "rec_yds": g(rec, "YDS"), "rec_td": g(rec, "TD"), "targets": g(rec, "TGTS"),
    })
    out["rush_rec_yds"] = out["rush_yds"] + out["rec_yds"]
    out["anytime_td"] = out["rush_td"] + out["rec_td"]
    out["listed"] = sorted(cats.keys())
    return out


def snap_line(src: Sources, week: int, player: str):
    rows = [r for r in src.snaps() if int(r["week"]) == week and norm(r["player"]) == norm(player)]
    if not rows:
        return None
    r = rows[0]
    prior = [x for x in src.snaps() if norm(x["player"]) == norm(player) and int(x["week"]) < week
             and int(x["week"]) >= week - 3]
    avg = round(sum(float(x["offense_pct"]) for x in prior) / len(prior), 3) if prior else None
    return {"snaps": int(float(r["offense_snaps"])), "pct": float(r["offense_pct"]), "prior3_pct": avg,
            "prior_games": len(prior), "team": team(r["team"])}


def season_usage(src: Sources, week: int, player: str):
    rows = [r for r in src.stats() if norm(r.get("player_display_name")) == norm(player) and int(r["week"]) < week]
    if not rows:
        return None
    rows = sorted(rows, key=lambda r: int(r["week"]))[-5:]
    avg = lambda k: round(sum(num(r.get(k)) or 0 for r in rows) / len(rows), 1)
    return {"games": len(rows), "targets": avg("targets"), "carries": avg("carries"), "receptions": avg("receptions"),
            "rec_yds": avg("receiving_yards"), "rush_yds": avg("rushing_yards"), "pass_att": avg("attempts")}


def game_context(src: Sources, game: dict, week: int):
    ctx = {"game": game["key"], "final": game.get("final")}
    if not game.get("final"):
        return ctx
    a, h = game["away"], game["home"]
    ctx["score"] = f"{a} {game['away_score']} - {h} {game['home_score']}"
    ctx["scores"] = {a: game["away_score"], h: game["home_score"]}
    plays = {}
    for t, st in (game.get("teams") or {}).items():
        plays[t] = num(st.get("totalOffensivePlays"))
    ctx["plays"] = plays
    gid = f"{game.get('season', 2026)}_{week:02d}_{a}_{h}"
    rows = [r for r in src.pbp() if r.get("game_id") == gid or
            (r.get("week") == str(week) and team(r.get("home_team")) == h and team(r.get("away_team")) == a)]
    if rows:
        ctx["roof"] = rows[0].get("roof")
        w = rows[0].get("weather") or ""
        ctx["weather"] = w.strip() or None
        m = re.search(r"Wind:\s*[A-Z]*\s*(\d+)\s*mph", w)
        ctx["wind_mph"] = int(m.group(1)) if m else None
        ctx["rain"] = bool(re.search(r"rain|shower|snow", w, re.I))
        inj = sorted({m.group(1) for r in rows for m in [re.search(r"Injury Update:\s*([A-Z]+-\d+-[A-Za-z.'\- ]+?)(?: has| is| was| returned|$)", r.get("desc") or "")] if m})
        ctx["in_game_injuries"] = inj
        tds = defaultdict(int)
        for r in rows:
            if r.get("touchdown") == "1" and (r.get("pass_touchdown") == "1" or r.get("rush_touchdown") == "1"):
                tds[r.get("td_player_name") or ""] += 1
        ctx["td_scorers"] = dict(tds)
    return ctx


def archive_rows(hub: Path, season: int, week: int):
    p = hub / f"pick-archive-{season}-w{week:02d}.json"
    if not p.exists():
        return {}, None
    d = json.loads(p.read_text())
    out, caps = {}, {}
    for g, v in (d.get("board") or {}).items():
        caps[g] = v.get("captured_at")
        for r in v.get("rows") or []:
            out[(norm(r["player"]), r["stat"])] = dict(r, captured_at=v.get("captured_at"))
    return out, caps


# ---------------------------------------------------------------- grading

def leg_parts(leg: dict):
    return leg.get("parts") if leg.get("group") else [leg]


def grade_one(part: dict, slip: dict, src: Sources, arch: dict):
    week = slip["week"]
    game = src.game(slip["date"], part["game"])
    game["season"] = slip["season"]
    market = part["market"]
    res = {"player": part["player"], "game": part["game"], "market": market,
           "label": leg_label(part), "price": part.get("price")}
    if not game.get("final"):
        res.update({"result": "pending", "why": ["Game not final yet."]})
        return res
    ps = player_stats(game, part["player"])
    if ps is None:
        res.update({"result": "ungraded", "why": ["No box score available."]})
        return res
    actual = ps.get(market)
    res["actual"] = actual
    res["team"] = ps.get("team")
    res["snaps"] = snap_line(src, week, part["player"])
    if not res["team"] and res["snaps"]:
        res["team"] = res["snaps"]["team"]
    if market == "anytime_td":
        hit = actual >= 1
        res["line"] = 0.5
        res["margin"] = actual - 0.5
    else:
        if part.get("threshold") is not None:
            thr = float(part["threshold"])
            line = thr - 0.5 if part.get("side", "over") == "over" else thr + 0.5
            res["alt"] = f"{int(thr)}+" if part.get("side", "over") == "over" else f"{int(thr)} or fewer"
        else:
            line = float(part["line"])
        side = part.get("side", "over")
        res["line"], res["side"] = line, side
        if actual == line:
            res.update({"result": "push", "margin": 0})
            hit = None
        else:
            hit = actual > line if side == "over" else actual < line
            res["margin"] = round((actual - line) if side == "over" else (line - actual), 1)
    if hit is not None:
        res["result"] = "win" if hit else "loss"
    res["box"] = {k: ps[k] for k in ("targets", "receptions", "rec_yds", "rush_att", "rush_yds", "pass_att",
                                     "completions", "pass_yds", "pass_td", "rush_td", "rec_td")}
    res["box"]["on_box_score"] = ps["found"]
    # closing line from the last pre-kick board capture
    cm = CLOSE_MARKET.get(market)
    row = arch.get((norm(part["player"]), cm)) if cm else None
    close = None
    if row:
        close = {"market": cm, "line": row.get("line"), "over": row.get("over"), "under": row.get("under"),
                 "book": row.get("book"), "captured_at": row.get("captured_at"), "sim_mean": row.get("mean"),
                 "sim_p_over": row.get("p_over")}
        if market == "anytime_td" and part.get("price") is not None and row.get("over") is not None:
            close["clv_pts"] = round((implied(row["over"]) - implied(part["price"])) * -100, 1)
            # positive = the price taken pays more than the close (took a bigger price than the close)
            close["clv_pts"] = round((implied(row["over"]) - implied(part["price"])) * 100, 1)
        elif part.get("price") is not None and res.get("line") == row.get("line"):
            cp = row.get("over") if res.get("side", "over") == "over" else row.get("under")
            if cp is not None:
                close["clv_pts"] = round((implied(cp) - implied(part["price"])) * 100, 1)
    res["close"] = close
    res["_arch_rush_att"] = (arch.get((norm(part["player"]), "rush_att")) or {}).get("mean")
    res["season_usage"] = season_usage(src, week, part["player"])
    return res


def arch_lookup(res: dict, stat: str):
    return res.get("_arch_rush_att") if stat == "rush_att" else None


def leg_label(part: dict) -> str:
    m = MARKET_LABEL.get(part["market"], part["market"])
    if part["market"] == "anytime_td":
        return f"{part['player']} anytime TD" + (f" {fmt_price(part['price'])}" if part.get("price") is not None else "")
    if part.get("threshold") is not None:
        return f"{part['player']} {int(part['threshold'])}+ {m}" if part.get("side", "over") == "over" else f"{part['player']} under {int(part['threshold']) + 1} {m}"
    return f"{part['player']} {'O' if part.get('side', 'over') == 'over' else 'U'}{part['line']} {m}"


def explain(res: dict, ctx: dict):
    """Why factors with real numbers, plus lesson tags."""
    if res["result"] in ("pending", "ungraded"):
        return
    why, tags = [], []
    b, sn, su, cl = res["box"], res.get("snaps"), res.get("season_usage"), res.get("close")
    mk, won = res["market"], res["result"] == "win"
    unit = {"rec_yds": "rec yds", "receptions": "catches", "rush_yds": "rush yds", "pass_td": "pass TDs"}.get(mk, mk)
    if mk == "anytime_td":
        why.append(f"{'Scored' if won else 'No TD'}: {int(b['rush_td'])} rush TD, {int(b['rec_td'])} rec TD.")
    else:
        m = res["margin"]
        why.append(f"Finished {fmt_n(res['actual'])} {unit}. Needed {need_text(res)}: "
                   f"{'cleared by' if m > 0 else 'missed by'} {fmt_n(abs(m))}.")
    # usage
    if mk in ("rec_yds", "receptions"):
        t = b["targets"]
        base = su["targets"] if su else None
        s = f"Targets: {int(t)}" + (f" (season avg {base} over last {su['games']})" if base is not None else "")
        s += f", {int(b['receptions'])} {'catch' if b['receptions'] == 1 else 'catches'} for {fmt_n(b['rec_yds'])} yds"
        if b["receptions"]:
            s += f" ({round(b['rec_yds'] / b['receptions'], 1)} per catch)"
        why.append(s + ".")
        if not won and base and t <= 0.6 * base:
            tags.append("volume miss")
        if not won and t >= 1 and b["receptions"] == 0:
            tags.append("targets, no catches")
        if not won and base and t > 0.6 * base and b["receptions"] and res.get("margin", 0) < 0:
            tags.append("efficiency miss" if b["rec_yds"] / max(b["receptions"], 1) < 8 else "short of the number")
    elif mk in ("rush_yds", "rush_att", "rush_rec_yds"):
        c = b["rush_att"]
        base = su["carries"] if su else None
        s = f"Carries: {int(c)}" + (f" (season avg {base} over last {su['games']})" if base is not None else "")
        if c:
            s += f", {round(b['rush_yds'] / c, 1)} yds per carry"
        why.append(s + ".")
        proj_c = None
        pc = arch_lookup(res, "rush_att")
        if pc is not None:
            proj_c = pc
            why.append(f"Hub sim projected {fmt_n(pc)} carries.")
        if not won and ((base and c <= 0.6 * base) or (proj_c and c <= 0.6 * proj_c)):
            tags.append("volume miss")
    elif mk in ("pass_yds", "pass_td", "completions"):
        why.append(f"Passing: {int(b['completions'])}/{int(b['pass_att'])}, {fmt_n(b['pass_yds'])} yds, {int(b['pass_td'])} TD.")
    if mk == "anytime_td":
        opp = b["rush_att"] + b["targets"]
        why.append(f"Touches: {int(b['rush_att'])} carries + {int(b['targets'])} targets.")
    # snaps
    if sn:
        s = f"Snaps: {sn['snaps']} ({round(sn['pct'] * 100)}% of offense)"
        if sn.get("prior3_pct") is not None:
            s += f", prior {sn['prior_games']}-game avg {round(sn['prior3_pct'] * 100)}%"
            if sn["pct"] <= sn["prior3_pct"] - 0.2:
                tags.append("role cut")
        why.append(s + ".")
    elif not b["on_box_score"]:
        why.append("Not on the box score.")
    if not b["on_box_score"] and sn:
        why.append("Played snaps but recorded no stat in this market.")
    # projection
    if cl and cl.get("sim_mean") is not None and mk != "anytime_td":
        why.append(f"Hub sim projection {fmt_n(cl['sim_mean'])}, closing main line {cl['line']}.")
    elif cl and mk == "anytime_td" and cl.get("over") is not None:
        why.append(f"Closing anytime TD price {fmt_price(cl['over'])} ({cl['book']}).")
    # game script
    if ctx.get("final") and res.get("team"):
        t = res["team"]
        opp = [x for x in ctx["scores"] if x != t]
        me, them = ctx["scores"].get(t), ctx["scores"].get(opp[0]) if opp else None
        if me is not None and them is not None:
            diff = me - them
            why.append(f"Game script: {ctx['score']}, {'won' if diff > 0 else 'lost' if diff < 0 else 'tied'} by {abs(diff)}"
                       + (f"; team plays {int(ctx['plays'].get(t) or 0)}" if ctx.get("plays") else "") + ".")
            if not won and diff <= -10 and mk in ("rush_yds", "rush_att", "anytime_td"):
                tags.append("script flip")
            if not won and diff <= -7 and mk in ("rec_yds", "receptions") and b["targets"] <= 2:
                tags.append("script flip")
    if ctx.get("roof") in ("outdoors", "open", "closed") and ctx.get("weather"):
        why.append(f"Weather (nflverse game record): {ctx['weather']}.")
        if not won and ((ctx.get("wind_mph") or 0) >= 15 or ctx.get("rain")):
            tags.append("weather hit")
    elif ctx.get("roof") == "dome":
        why.append("Indoors (dome): weather not a factor.")
    last = (norm(res["player"]).split() or ["?"])[-1]
    inj = [x for x in ctx.get("in_game_injuries") or [] if len(last) > 2 and re.search(r"[A-Z]\." + re.escape(last) + r"\b", norm(x)) or
           (len(last) > 2 and (" " + last) in (" " + norm(x)))]
    if inj:
        why.append("In-game injury noted: " + "; ".join(inj))
        tags.append("injury exit")
    # CLV
    if cl and cl.get("clv_pts") is not None:
        c = cl["clv_pts"]
        why.append(f"CLV {c:+} pts vs the close.")
        if c > 0 and not won:
            tags.append("beat the close but lost")
        if c < -2:
            tags.append("bad price")
    else:
        why.append("CLV n/a: leg price not on the slip" if res.get("price") is None else "CLV n/a: no closing price captured")
    if won and res.get("margin") is not None and mk != "anytime_td" and 0 < res["margin"] <= 1:
        tags.append("barely cashed")
    if not won and res.get("margin") is not None and -3 <= res["margin"] < 0 and mk in ("rec_yds", "rush_yds", "pass_yds"):
        tags.append("near miss")
    if not won and cl and cl.get("line") is not None and res.get("alt") and res.get("side", "over") == "over" \
            and mk in ("rec_yds", "rush_yds", "pass_yds") and res["line"] > float(cl["line"]):
        tags.append("alt above the closing line")
        why.append(f"The alt needed {fmt_n(res['line'] + 0.5)}+, above the closing main line of {cl['line']}.")
    if won and not tags:
        tags.append("hit as expected")
    if not won and not tags:
        tags.append("variance")
    res.pop("_arch_rush_att", None)
    res["why"], res["tags"] = why, tags


def need_text(res):
    if res.get("alt"):
        return res["alt"] + " " + MARKET_LABEL.get(res["market"], res["market"])
    return ("over " if res.get("side", "over") == "over" else "under ") + fmt_n(res["line"]) + " " + MARKET_LABEL.get(res["market"], res["market"])


def fmt_n(x):
    if x is None:
        return "—"
    x = float(x)
    return str(int(x)) if x.is_integer() else str(round(x, 1))


def slip_summary(slip: dict, legs: list[dict]):
    graded = [l for l in legs if l["result"] in ("win", "loss", "push")]
    wins = sum(1 for l in legs if l["result"] == "win")
    losses = [l for l in legs if l["result"] == "loss"]
    pending = any(l["result"] in ("pending", "ungraded") for l in legs)
    stake = float(slip.get("stake") or 0)
    charged = float(slip.get("charged") or stake)
    out = {"legs": len(legs), "legs_hit": wins, "legs_missed": len(losses)}
    if pending:
        out.update({"result": "pending", "net": None})
        return out
    won = not losses
    net = round((float(slip.get("to_pay") or 0) - charged) if won else -charged, 2)
    if slip.get("bonus") and won:
        net = round(float(slip.get("to_pay") or 0) - stake, 2)
    out.update({"result": "win" if won else "loss", "net": net, "charged": charged})
    hit_rate = wins / max(1, len(legs))
    killers = [l["label"] for l in losses]
    if won:
        verdict = "CASHED. Every leg hit."
    elif len(losses) == 1:
        verdict = f"LOST BY ONE LEG: {killers[0]}."
    else:
        verdict = f"LOST. {len(losses)} legs missed: " + ", ".join(killers) + "."
    if len(legs) >= 6:
        verdict += f" A {len(legs)}-leg ticket needs every leg; {wins} of {len(legs)} hit ({round(hit_rate * 100)}%) and it still paid $0."
    out["verdict"] = verdict
    out["one_leg_away"] = (not won) and len(losses) == 1
    # process grade
    tags = Counter(t for l in legs for t in l.get("tags", []))
    proc = []
    if len(legs) >= 6:
        proc.append("bad bet: long ladder")
    if tags.get("volume miss") or tags.get("role cut"):
        proc.append("bad bet: role/volume risk")
    if tags.get("beat the close but lost"):
        proc.append("good bet, bad result")
    if not proc:
        proc.append("good bet, bad result" if not won and hit_rate >= 0.6 else ("bad bet" if not won else "good bet"))
    out["process"] = proc
    return out


LESSON_TEXT = {
    "volume miss": "Volume miss: the player got far fewer targets or carries than his season norm or the projection. Check role and workload before taking alt yards.",
    "role cut": "Role cut: snap share dropped 20+ points vs his recent games. Snap share is the first thing to check.",
    "script flip": "Script flip: the game went the wrong way for this player's role.",
    "targets, no catches": "Targets with no catches: a low alt can still die on drops or throwaways.",
    "efficiency miss": "Efficiency miss: volume was there, yards per catch were not.",
    "short of the number": "Short of the number with normal volume.",
    "beat the close but lost": "Beat the close but lost: good bet, bad result. Keep making these.",
    "bad price": "Bad price: took a worse number than the close.",
    "weather hit": "Weather hit: wind or rain cut into passing production.",
    "injury exit": "Injury exit: left the game.",
    "near miss": "Near miss: lost by 3 or fewer.",
    "alt above the closing line": "Alt set above the closing main line: a long shot dressed up as a safe alt. Keep alts under the main line.",
    "barely cashed": "Barely cashed: won by 1 or less. Thin margin.",
    "variance": "Variance: no clear usage, role or script cause.",
    "hit as expected": "Hit as expected.",
}


def build(args):
    slips_doc = json.loads(Path(args.slips).read_text())
    hub = Path(args.hub_data)
    cache = Path(args.cache)
    seasons = sorted({s["season"] for s in slips_doc["slips"]}) or [2026]
    src = Sources(seasons[-1], cache, args.offline)
    unit = float(slips_doc.get("unit_dollars") or 5.0)
    reviews, lesson_rows = [], []
    arch_cache = {}
    for slip in slips_doc["slips"]:
        wk = (slip["season"], slip["week"])
        if wk not in arch_cache:
            arch_cache[wk] = archive_rows(hub, *wk)
        arch, caps = arch_cache[wk]
        legs, ctxs = [], {}
        for leg in slip["legs"]:
            parts = [grade_one(p, slip, src, arch) for p in leg_parts(leg)]
            for p in parts:
                g = p["game"]
                if g not in ctxs:
                    ctxs[g] = game_context(src, src.game(slip["date"], g), slip["week"])
                explain(p, ctxs[g])
                p["context"] = {k: ctxs[g].get(k) for k in ("score", "plays", "roof", "weather", "wind_mph")}
            if leg.get("group"):
                res = "pending" if any(p["result"] in ("pending", "ungraded") for p in parts) else (
                    "win" if all(p["result"] == "win" for p in parts) else "loss")
                tags = sorted({t for p in parts for t in p.get("tags", []) if t not in ("hit as expected",)})
                legs.append({"label": leg.get("label") or "SGP", "group": leg["group"], "game": leg.get("game"),
                             "price": leg.get("price"), "result": res, "parts": parts, "tags": tags,
                             "why": [f"{p['label']}: {p['result'].upper()}" for p in parts]})
            else:
                legs.append(parts[0])
        summary = slip_summary(slip, legs)
        flat = legs  # ticket legs: an SGP group counts as one leg, same as the sportsbook counts it
        tagc = Counter(t for p in flat for t in p.get("tags", []))
        lessons = []
        missed = [l for l in legs if l["result"] == "loss"]
        if len(legs) >= 6 and summary.get("result") == "loss":
            lessons.append(f"{len(legs)}-leg ladder at {fmt_price(round((slip['to_pay'] / slip['stake'] - 1) * 100))}: "
                           f"{summary['legs_hit']} of {len(legs)} legs hit and it still lost. Long ladders need everything to go right.")
        for l in missed:
            for p in (l.get("parts") or [l]):
                if p["result"] == "loss":
                    lessons.append(f"{p['label']} missed: " + " ".join(p.get("why", [])[:2]))
        if not slip.get("legs_complete", True):
            lessons.append("Slip logged from a partial screenshot: legs off-screen are unknown.")
        reviews.append({
            "id": slip["id"], "label": slip.get("label"), "date": slip["date"], "week": slip["week"],
            "book": slip.get("book"), "type": slip.get("type"), "stake": slip.get("stake"), "fee": slip.get("fee"),
            "charged": slip.get("charged"), "to_pay": slip.get("to_pay"), "protect": slip.get("protect"),
            "legs_complete": slip.get("legs_complete", True), "note": slip.get("note"),
            "summary": summary, "legs": legs, "lessons": lessons,
            "games": {g: {k: c.get(k) for k in ("score", "plays", "roof", "weather")} for g, c in ctxs.items()},
        })
        for p in flat:
            for q in (p.get("parts") or [p]):
                if q["result"] in ("win", "loss", "push"):
                    lesson_rows.append({"slip": slip["id"], "week": slip["week"], "player": q["player"], "market": q["market"],
                                        "leg": p["label"], "result": q["result"], "margin": q.get("margin"), "tags": q.get("tags", []),
                                        "clv_pts": (q.get("close") or {}).get("clv_pts")})
    settled = [r for r in reviews if r["summary"].get("result") in ("win", "loss")]
    all_parts = [p for r in reviews for l in r["legs"] for p in (l.get("parts") or [l]) if p["result"] in ("win", "loss", "push")]
    tagc = Counter(t for p in all_parts for t in p.get("tags", []))
    ticket_legs = [l for r in reviews for l in r["legs"] if l["result"] in ("win", "loss", "push")]
    net = round(sum(r["summary"]["net"] for r in settled), 2)
    clvs = [(p.get("close") or {}).get("clv_pts") for p in all_parts]
    clvs = [c for c in clvs if c is not None]
    by_count = defaultdict(lambda: {"slips": 0, "won": 0, "net": 0.0})
    for r in settled:
        k = "1-3" if len(r["legs"]) <= 3 else "4-5" if len(r["legs"]) <= 5 else "6+"
        by_count[k]["slips"] += 1
        by_count[k]["won"] += r["summary"]["result"] == "win"
        by_count[k]["net"] = round(by_count[k]["net"] + r["summary"]["net"], 2)
    learning = []
    long_lost = [r for r in settled if len(r["legs"]) >= 6 and r["summary"]["result"] == "loss"]
    if long_lost:
        hits = sum(r["summary"]["legs_hit"] for r in long_lost)
        tot = sum(r["summary"]["legs"] for r in long_lost)
        learning.append(f"Long ladders: {len(long_lost)} ticket" + ("s" if len(long_lost) != 1 else "") + f" with 6+ legs lost even though {hits} of {tot} legs hit. Every leg has to land.")
    miss_parts = [p for p in all_parts if p["result"] == "loss"]
    tc = Counter(t for p in miss_parts for t in p.get("tags", []))
    for t, n in tc.most_common():
        if t in ("variance",):
            continue
        learning.append(f"{LESSON_TEXT.get(t, t)} ({n} missed leg{'s' if n != 1 else ''})")
    if tc.get("variance"):
        learning.append(f"{LESSON_TEXT['variance']} ({tc['variance']} missed legs)")
    if not clvs:
        learning.append("CLV not measured yet: Nick's slips were logged without leg prices, and alt legs have no stored alt price history.")
    agg = {
        "slips": len(reviews), "settled": len(settled),
        "record": {"win": sum(r["summary"]["result"] == "win" for r in settled),
                   "loss": sum(r["summary"]["result"] == "loss" for r in settled)},
        "net_dollars": net, "net_units": round(net / unit, 2), "unit_dollars": unit,
        "charged": round(sum(float(r.get("charged") or r.get("stake") or 0) for r in settled), 2),
        "legs": len(ticket_legs), "legs_hit": sum(l["result"] == "win" for l in ticket_legs),
        "leg_hit_pct": round(sum(l["result"] == "win" for l in ticket_legs) / max(1, len(ticket_legs)), 3),
        "selections": len(all_parts), "selections_hit": sum(p["result"] == "win" for p in all_parts),
        "clv_avg_pts": round(sum(clvs) / len(clvs), 2) if clvs else None, "clv_n": len(clvs),
        "one_leg_away": sum(1 for r in settled if r["summary"].get("one_leg_away")),
        "by_leg_count": dict(by_count),
        "top_lessons": [{"tag": t, "count": n, "text": LESSON_TEXT.get(t, t)} for t, n in tagc.most_common()],
        "learning": learning,
    }
    doc = {
        "version": 1, "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": "Grades: ESPN final box scores. Snaps: nflverse snap counts. Weather/roof/TD scorers: nflverse play-by-play. "
                   "Closing lines and sim projections: hub pick archive (last capture before kickoff). Season usage: nflverse weekly stats.",
        "analysis_only": True,
        "aggregate": agg, "slips": reviews, "data_notes": sorted(set(src.notes)),
    }
    lessons_feed = {"version": 1, "built_at": doc["built_at"], "for": "hub/war_learning.py: read-only lessons from Nick's real slips",
                    "legs": lesson_rows, "tag_counts": dict(tagc),
                    "slip_process": [{"id": r["id"], "week": r["week"], "result": r["summary"].get("result"),
                                      "legs": len(r["legs"]), "process": r["summary"].get("process")} for r in reviews]}
    for path, payload in ((Path(args.out), doc), (ROOT / "data" / "slip_reviews.json", doc),
                          (ROOT / "data" / "slip_lessons.json", lessons_feed)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"slips": len(reviews), "record": agg["record"], "net": net, "legs": f"{agg['legs_hit']}/{agg['legs']}",
                      "notes": doc["data_notes"]}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slips", default=str(ROOT / "data" / "nick_slips.json"))
    ap.add_argument("--hub-data", default=str(ROOT / "pwa" / "data"))
    ap.add_argument("--cache", default=str(ROOT / ".slip-cache"))
    ap.add_argument("--out", default=str(ROOT / "pwa" / "data" / "slip_reviews.json"))
    ap.add_argument("--offline", action="store_true")
    build(ap.parse_args())
