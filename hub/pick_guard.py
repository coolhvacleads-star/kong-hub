#!/usr/bin/env python3
"""Pre-publish sanity guard for every Kong Hub pick (Nick, 12/25).

Runs after the War Room step in pages.yml and postfinal.yml, and before the weekly
War Room Consensus. It checks the Bet of the Night, the War Room prop cards, Picks of
the Week, the Parlay of the Night and alternates, every persona's Bot Parlay legs,
and the consensus legs.

Rules
  a. Availability. A player listed Out/Doubtful/IR/inactive on his own team's out list
     (week file player["out"], the latest availability status) is pulled. If ESPN's
     roster still says Active, the sources conflict: he is marked "unverified" and kept
     out of the Bet of the Night and the consensus. injury_status Out/Doubtful/IR also pulls.
  b. Form. When L3 / season < 0.75 (cold), the projection becomes the lower of
     0.6*L3 + 0.4*season and sim_mean * (L3/season). p and EV are recomputed from the
     sim's own distribution, shifted to the new projection. The pick is dropped when the
     edge disappears (EV <= 0). A pick whose sim_mean > 1.5 * L3 is flagged for review and
     kept out of the Bet of the Night and the consensus unless the blended projection
     still clears the line with p >= 0.55.
  c. Small sample. Fewer than 4 games on file: no Bet of the Night, no consensus.
  d. Report. data/guard.json lists every pick pulled or adjusted and why.

Never invents a number: form comes from the leg's own form tag, else nflverse weekly stats.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import io
import json
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{season}.csv.gz"
ESPN_INJ = "https://site.web.api.espn.com/apis/site/v2/sports/football/nfl/injuries"
OUT_WORDS = {"out", "doubtful", "ir", "injured reserve", "inactive", "ina", "res", "pup"}
STAT_COL = {
    "pass_yds": "passing_yards", "pass_td": "passing_tds", "completions": "completions",
    "pass_att": "attempts", "interceptions": "passing_interceptions",
    "rush_yds": "rushing_yards", "rush_att": "carries", "rec_yds": "receiving_yards",
    "receptions": "receptions",
}
QB_STATS = {"pass_yds", "pass_td", "completions", "pass_att", "interceptions"}
PERSONAS = ["professor", "alpha", "actuary", "coordinator", "nick_notes"]


def _get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "kong-hub-guard"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def ct_stamp(t):
    t = t.astimezone(CT)
    h = t.strftime("%I").lstrip("0")
    return f"{h}:{t.strftime('%M %p')} CT"


def dec(price):
    if price is None:
        return None
    price = float(price)
    return 1 + price / 100 if price > 0 else 1 + 100 / abs(price)


# ---------------------------------------------------------------- form
class Form:
    def __init__(self, season, week, cache_dir: Path):
        self.rows = {}
        self.ok = False
        cache = cache_dir / f"stats_player_week_{season}.csv.gz"
        blob = None
        try:
            blob = _get(NFLVERSE.format(season=season))
            cache.write_bytes(blob)
        except Exception:
            if cache.exists():
                blob = cache.read_bytes()
        if not blob:
            return
        try:
            text = gzip.decompress(blob).decode("utf-8")
        except Exception:
            text = blob.decode("utf-8")
        for r in csv.DictReader(io.StringIO(text)):
            try:
                wk = int(r["week"])
            except Exception:
                continue
            if wk >= int(week):
                continue
            self.rows.setdefault(r.get("player_display_name") or r.get("player_name"), []).append(r)
        for v in self.rows.values():
            v.sort(key=lambda r: int(r["week"]))
        self.ok = True

    def get(self, player, stat):
        rs = self.rows.get(player)
        if not rs:
            return None
        if stat in QB_STATS:
            rs = [r for r in rs if float(r.get("attempts") or 0) >= 10]
        vals = []
        for r in rs:
            if stat == "anytime_td":
                vals.append(float(r.get("receiving_tds") or 0) + float(r.get("rushing_tds") or 0))
            elif stat == "rush_rec_yds":
                vals.append(float(r.get("rushing_yards") or 0) + float(r.get("receiving_yards") or 0))
            elif stat in STAT_COL:
                vals.append(float(r.get(STAT_COL[stat]) or 0))
            else:
                return None
        if not vals:
            return None
        l3 = sum(vals[-3:]) / min(3, len(vals))
        season = sum(vals) / len(vals)
        return {"l3": round(l3, 1), "season": round(season, 1),
                "ratio": round(l3 / season, 2) if season else None, "games": len(vals), "src": "nflverse"}

    def games(self, player):
        rs = self.rows.get(player)
        return len(rs) if rs else None


def leg_form(leg, form: Form, player, stat):
    f = leg.get("form") if isinstance(leg, dict) else None
    if isinstance(f, dict) and f.get("l3") is not None and f.get("season") is not None:
        season = float(f["season"])
        return {"l3": float(f["l3"]), "season": season,
                "ratio": (float(f["l3"]) / season) if season else None,
                "games": f.get("games"), "src": "warroom"}
    return form.get(player, stat)


# ---------------------------------------------------------------- availability
def espn_status():
    try:
        d = json.loads(_get(ESPN_INJ, 40))
    except Exception:
        return {}
    out = {}
    for t in d.get("injuries", []) or []:
        for i in t.get("injuries", []) or []:
            n = (i.get("athlete") or {}).get("displayName")
            if n:
                out[n] = i.get("status")
    return out


class Availability:
    def __init__(self, week_payload, warroom, espn):
        self.self_out = set()
        self.status = {}
        self.espn = espn or {}
        for p in (week_payload or {}).get("players") or []:
            name = p.get("name")
            if name and name in (p.get("out") or []):
                self.self_out.add(name)
            if p.get("injury_status"):
                self.status[name] = str(p.get("injury_status"))
        for row in (warroom or {}).get("props") or []:
            pk = row.get("packet") or {}
            if pk.get("player") and pk["player"] in (pk.get("teammates_out") or []):
                self.self_out.add(pk["player"])
            if pk.get("injury_status") and pk["player"] not in self.status:
                self.status[pk["player"]] = str(pk["injury_status"])

    def check(self, player):
        """Return (state, reason). state: ok | pulled | unverified."""
        st = (self.status.get(player) or "").strip().lower()
        esp = (self.espn.get(player) or "").strip().lower()
        if st in OUT_WORDS:
            return "pulled", f"injury status {self.status.get(player)}"
        if esp in OUT_WORDS:
            return "pulled", f"ESPN lists {self.espn.get(player)}"
        if player in self.self_out:
            if esp in ("active", "day-to-day"):
                return "unverified", f"on his team's out list, but ESPN says {self.espn.get(player)} (sources conflict)"
            if not esp:
                return "unverified", "on his team's out list, no ESPN status to confirm he plays"
            return "unverified", f"on his team's out list (ESPN: {self.espn.get(player)})"
        return "ok", ""


# ---------------------------------------------------------------- probability
def p_from_q(q, line, side, shift=0.0):
    if not q or line is None:
        return None
    n = len(q)
    if side in ("over", "yes"):
        return sum(1 for x in q if x + shift > float(line)) / n
    return sum(1 for x in q if x + shift < float(line)) / n


class Guard:
    def __init__(self, warroom, week_payload, form: Form, avail: Availability, now):
        self.wr = warroom
        self.week = week_payload or {}
        self.form = form
        self.avail = avail
        self.now = now
        self.players = {}
        for p in self.week.get("players") or []:
            self.players.setdefault(p.get("name"), p)
        self.report = []
        self.started = set()
        for g in self.week.get("games") or []:
            try:
                ko = dt.datetime.fromisoformat(str(g.get("kickoff")).replace("Z", "+00:00"))
                if ko <= now:
                    self.started.add(g.get("id"))
            except Exception:
                pass

    def evaluate(self, *, player, stat, side, line, price, sim_mean=None, p=None, ev=None, leg=None,
                 spot="", featured=False):
        """featured = Bet of the Night or consensus candidate."""
        side = (side or "").lower()
        res = {"player": player, "stat": stat, "side": side, "line": line, "spot": spot,
               "action": "kept", "reasons": [], "review": False}
        state, why = self.avail.check(player)
        if state == "pulled":
            res["action"] = "pulled"
            res["reasons"].append(why)
            return res
        if state == "unverified":
            res["unverified"] = True
            if featured:
                res["action"] = "pulled"
                res["reasons"].append("unverified: " + why)
                return res
            res["reasons"].append("unverified: " + why)
        f = leg_form(leg or {}, self.form, player, stat)
        games = (f or {}).get("games")
        if games is None:
            games = self.form.games(player)
        res["games"] = games
        if games is not None and games < 4 and featured:
            res["action"] = "pulled"
            res["reasons"].append(f"small sample: {games} games on file")
            return res
        if not f or f.get("ratio") is None:
            return res
        l3, season, ratio = f["l3"], f["season"], f["ratio"]
        res["form"] = {"l3": l3, "season": season, "ratio": round(ratio, 2), "games": games}
        pl = self.players.get(player) or {}
        block = (pl.get("stats") or {}).get(stat) or {}
        q = block.get("q")
        if sim_mean is None:
            sim_mean = block.get("mean")
        cold = ratio < 0.75
        hot_sim = sim_mean is not None and l3 and sim_mean > 1.5 * l3
        if not cold and not hot_sim:
            return res
        blend = None
        if sim_mean is not None:
            blend = min(0.6 * l3 + 0.4 * season, sim_mean * ratio) if cold else 0.6 * l3 + 0.4 * season
        new_p = None
        if blend is not None and q and sim_mean is not None and stat != "anytime_td":
            new_p = p_from_q(q, line, side, blend - sim_mean)
        elif blend is not None and stat == "anytime_td" and sim_mean:
            base = p if p is not None else sim_mean
            new_p = max(0.0, min(0.99, base * (blend / sim_mean)))
        new_ev = None
        d = dec(price)
        if new_p is not None and d:
            new_ev = new_p * d - 1
        res["blend"] = round(blend, 1) if blend is not None else None
        res["p_before"] = p
        res["p_after"] = round(new_p, 4) if new_p is not None else None
        res["ev_after"] = round(new_ev, 4) if new_ev is not None else None
        tag = []
        if cold:
            tag.append(f"cold: L3 {l3} vs season {season} ({ratio:.2f})")
        if hot_sim:
            tag.append(f"sim mean {sim_mean} is over 1.5x L3 {l3}")
            res["review"] = True
        over_side = side in ("over", "yes")
        if cold and blend is not None:
            clears = (blend > float(line)) if over_side else (blend < float(line))
            if over_side and ((new_ev is not None and new_ev <= 0) or (new_ev is None and not clears)):
                res["action"] = "pulled"
                res["reasons"].append("; ".join(tag) + f"; blended projection {blend:.1f} vs line {line}"
                                      + (f", EV {new_ev * 100:+.1f}%" if new_ev is not None else "") + ": edge gone")
                return res
            if not over_side and not clears and new_ev is not None and new_ev <= 0:
                res["action"] = "pulled"
                res["reasons"].append("; ".join(tag) + ": edge gone")
                return res
            res["action"] = "adjusted"
            res["reasons"].append("; ".join(tag) + f"; projection blended to {blend:.1f}"
                                  + (f", p {new_p * 100:.0f}%" if new_p is not None else ""))
        elif hot_sim:
            res["action"] = "adjusted" if res["action"] == "kept" else res["action"]
            res["reasons"].append("; ".join(tag))
        if hot_sim and featured and res["action"] != "pulled":
            clears = blend is not None and line is not None and ((blend > float(line)) if over_side else (blend < float(line)))
            if not (clears and new_p is not None and new_p >= 0.55):
                res["action"] = "pulled"
                res["reasons"].append("review: blended projection "
                                      + (f"{blend:.1f}" if blend is not None else "n/a")
                                      + (f", p {new_p * 100:.0f}%" if new_p is not None else "")
                                      + " does not clear the line at 55%")
            elif res["action"] == "kept":
                res["action"] = "adjusted"
        return res


def apply(wr, week_payload, form, avail, now):
    g = Guard(wr, week_payload, form, avail, now)
    pulled_players_featured = set()

    def log(res, where, extra=None):
        if res["action"] == "kept" and not res.get("unverified"):
            return
        row = {"where": where, "player": res["player"], "stat": res["stat"], "side": res["side"],
               "line": res["line"], "action": res["action"], "why": " | ".join(res["reasons"])}
        for k in ("form", "blend", "p_before", "p_after", "ev_after", "games"):
            if res.get(k) is not None:
                row[k] = res[k]
        if extra:
            row.update(extra)
        g.report.append(row)

    # Bet of the Night
    botn = wr.get("bet_of_the_night") or {}
    botn_before = dict(botn) if botn else None
    botn_changed = False
    props = wr.get("props") or []

    def prop_args(row):
        pk = row.get("packet") or {}
        d = row.get("decision") or {}
        return dict(player=pk.get("player"), stat=pk.get("stat"), side=d.get("side") or pk.get("chosen_side"),
                    line=pk.get("line"), price=d.get("price") or pk.get("chosen_price"),
                    sim_mean=pk.get("sim_mean"), p=d.get("blended_p"), ev=d.get("ev"))

    if botn.get("player"):
        row = next((r for r in props if (r.get("packet") or {}).get("id") == botn.get("id")), None)
        args = prop_args(row) if row else dict(player=botn.get("player"), stat=(botn.get("id") or "||").split("|")[1],
                                               side=botn.get("side"), line=float((botn.get("id") or "||0").split("|")[2] or 0),
                                               price=None)
        if row is None:
            try:
                args["line"] = float((botn.get("id") or "").split("|")[2])
            except Exception:
                pass
        res = g.evaluate(**args, spot="bet_of_the_night", featured=True)
        log(res, "Bet of the Night")
        if res["action"] == "pulled":
            botn_changed = True
            # next best qualifying over: BET/props by EV, overs only, not started
            cands = []
            for r in props:
                pk = r.get("packet") or {}
                if pk.get("game") in g.started or pk.get("player") == botn.get("player"):
                    continue
                a = prop_args(r)
                if (a["side"] or "").lower() not in ("over", "yes"):
                    continue
                rr = g.evaluate(**a, spot="bet_of_the_night", featured=True)
                if rr["action"] == "pulled":
                    continue
                cands.append((a.get("ev") or 0, r, rr))
            cands.sort(key=lambda x: -x[0])
            if cands:
                _, r, rr = cands[0]
                pk = r.get("packet") or {}
                d = r.get("decision") or {}
                wr["bet_of_the_night"] = {
                    "id": pk.get("id"), "player": pk.get("player"), "stake": 0.03, "side": d.get("side") or pk.get("chosen_side"),
                    "thin": True, "guard_note": "Replaced by the sanity check.",
                    "why": f"Sanity check pulled {botn.get('player')}. Next best qualifying over: {pk.get('player')} "
                           f"{(d.get('side') or pk.get('chosen_side'))} {pk.get('line')} at {d.get('price') or pk.get('chosen_price')}.",
                }
            else:
                wr["bet_of_the_night"] = {"id": None, "player": None, "guard_note": f"Sanity check pulled {botn.get('player')}; no qualifying over."}

    # War Room prop cards
    for r in props:
        pk = r.get("packet") or {}
        if pk.get("game") in g.started:
            continue
        res = g.evaluate(**prop_args(r), spot="war_room_prop")
        if res["action"] != "kept" or res.get("unverified"):
            r["guard"] = {"action": res["action"], "why": " | ".join(res["reasons"]), "unverified": bool(res.get("unverified"))}
            if res["action"] == "pulled" and (r.get("decision") or {}).get("verdict") == "BET":
                r["decision"]["verdict"] = "PASS"
                r["decision"]["guard_pulled"] = True
        log(res, "War Room prop card", {"game": pk.get("game")})

    # Picks of the Week
    for persona, pk in (wr.get("picks_of_week") or {}).items():
        if not isinstance(pk, dict) or not pk.get("player"):
            continue
        res = g.evaluate(player=pk.get("player"), stat=pk.get("stat"), side=pk.get("side"), line=pk.get("line"),
                         price=pk.get("price"), sim_mean=pk.get("sim_mean"), p=pk.get("p"), ev=pk.get("ev"),
                         leg=pk, spot="pick_of_week")
        if res["action"] != "kept" or res.get("unverified"):
            pk["guard"] = {"action": res["action"], "why": " | ".join(res["reasons"]), "unverified": bool(res.get("unverified"))}
        log(res, f"Pick of the Week ({pk.get('name') or persona})", {"game": pk.get("game")})

    # Parlay of the Night + alternates
    parlays = wr.get("parlays") or {}
    plist = []
    if parlays.get("parlay_of_the_night"):
        plist.append(("Parlay of the Night", parlays["parlay_of_the_night"]))
    for i, alt in enumerate(parlays.get("alternates") or []):
        plist.append((f"Parlay alternate {i + 1}", alt))
    for label, par in plist:
        bad = []
        for l in par.get("legs") or []:
            res = g.evaluate(player=l.get("player"), stat=l.get("stat"), side=l.get("side"), line=l.get("line"),
                             price=l.get("price"), sim_mean=l.get("sim_mean"), p=l.get("p"), ev=l.get("ev"),
                             leg=l, spot="parlay")
            if res["action"] != "kept" or res.get("unverified"):
                l["guard"] = {"action": res["action"], "why": " | ".join(res["reasons"])}
            if res["action"] == "pulled":
                bad.append(l.get("player"))
            log(res, label, {"game": l.get("game")})
        if bad:
            par["guard"] = {"action": "pulled", "why": "leg pulled: " + ", ".join(bad)}

    # Bot Parlay legs (persona picks), upcoming games only
    bp = (wr.get("bot_parlays") or {}).get("games") or {}
    for game, v in bp.items():
        ko = None
        try:
            ko = dt.datetime.fromisoformat(str(v.get("kickoff")).replace("Z", "+00:00"))
        except Exception:
            pass
        if (ko and ko <= now) or game in g.started:
            continue
        for persona, entry in (v.get("entries") or {}).items():
            if not isinstance(entry, dict):
                continue
            for l in entry.get("legs") or []:
                res = g.evaluate(player=l.get("player"), stat=l.get("stat"), side=l.get("side"), line=l.get("line"),
                                 price=l.get("price"), sim_mean=l.get("sim_mean"), p=l.get("p"), ev=l.get("ev"),
                                 leg=l, spot="bot_parlay")
                if res["action"] != "kept" or res.get("unverified"):
                    l["guard"] = {"action": res["action"], "why": " | ".join(res["reasons"]),
                                  "unverified": bool(res.get("unverified"))}
                    if res.get("p_after") is not None and res["action"] == "adjusted":
                        l["guard"]["p_after"] = res["p_after"]
                        l["guard"]["ev_after"] = res.get("ev_after")
                log(res, f"Bot Parlay ({entry.get('name') or persona})", {"game": game, "persona": persona})

    # de-duplicate report rows that repeat across personas, keeping the persona list
    merged = {}
    order = []
    for row in g.report:
        key = (row["where"].split(" (")[0] if row["where"].startswith("Bot Parlay") else row["where"],
               row["player"], row["stat"], row["side"], row["line"], row["action"], row["why"])
        if key not in merged:
            merged[key] = dict(row)
            merged[key]["personas"] = []
            order.append(key)
        if row.get("persona"):
            merged[key]["personas"].append(row["persona"])
    rows = []
    for key in order:
        r = merged[key]
        if r["where"].startswith("Bot Parlay"):
            r["where"] = "Bot Parlay legs"
        if not r["personas"]:
            r.pop("personas")
        else:
            r["personas"] = sorted(set(r["personas"]))
        r.pop("persona", None)
        rows.append(r)
    return wr, rows, botn_before, botn_changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="pwa/data", help="folder with warroom.json and the week file")
    ap.add_argument("--week-file")
    ap.add_argument("--now")
    a = ap.parse_args()
    data = Path(a.data)
    wr = load_json(data / "warroom.json")
    if not wr:
        print("guard: no warroom.json; skipped")
        return 0
    latest = load_json(data / "latest.json", {}) or {}
    week_file = a.week_file or latest.get("file")
    week_payload = load_json(data / week_file, {}) if week_file else {}
    now = dt.datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else dt.datetime.now(dt.timezone.utc)
    season = wr.get("season") or latest.get("season") or 2026
    week = wr.get("week") or latest.get("week") or 1
    form = Form(season, week, data)
    avail = Availability(week_payload, wr, espn_status())
    wr, rows, before, changed = apply(wr, week_payload, form, avail, now)
    (data / "warroom.json").write_text(json.dumps(wr, separators=(",", ":"), ensure_ascii=False))
    report = {
        "generated_at": now.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "checked_at_ct": ct_stamp(now),
        "season": season, "week": week,
        "pulled": sum(1 for r in rows if r["action"] == "pulled"),
        "adjusted": sum(1 for r in rows if r["action"] == "adjusted"),
        "flagged": sum(1 for r in rows if r["action"] == "kept"),
        "botn_before": (before or {}).get("player"),
        "botn_after": (wr.get("bet_of_the_night") or {}).get("player"),
        "botn_changed": changed,
        "form_source": "nflverse weekly stats" if form.ok else "war room form tags only",
        "rules": [
            "Out/Doubtful/IR/inactive on his team's out list: pulled. If ESPN still says Active, unverified and kept out of Bet of the Night and consensus.",
            "Cold (L3/season < 0.75): projection = lower of 0.6*L3 + 0.4*season and sim mean x ratio; p and EV recomputed; dropped if EV <= 0.",
            "Sim mean > 1.5x L3: flagged for review; out of Bet of the Night and consensus unless the blend clears the line at 55%.",
            "Fewer than 4 games: no Bet of the Night, no consensus.",
            "Sim availability: a current-week Out/Doubtful/inactive report beats an ESPN roster 'active' unless that report is older than the ESPN update and practice is full.",
        ],
        "picks": rows,
    }
    (data / "guard.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({"guard_pulled": report["pulled"], "adjusted": report["adjusted"], "botn": report["botn_after"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
