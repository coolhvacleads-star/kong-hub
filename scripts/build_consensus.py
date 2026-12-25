#!/usr/bin/env python3
"""War Room Consensus: the weekly 5-leg prop parlay the War Room personas agree on.

Nick (12/25): every Thursday 6:00 PM CT the War Room bots meet as a team and lock one
consensus 5-leg prop parlay.

Inputs
  warroom.json  bot_parlays.games[*].entries[persona].legs  (each persona's own parlay legs, overs only)
                picks_of_week[persona]                       (each persona's Pick of the Week, can be an under)
                props[*].personas[persona].stance            (each persona's stance on the debated props)
  week file     players[*].stats[stat].books.dk / .fd        (DraftKings and FanDuel lines and prices, for line shopping)
  games         kickoff times, to drop games that already started

Score per prop = persona agreement (how many of the 5 personas back it)
               + model edge (EV and sim probability)
               + line value (best DK/FD price and line for that side)
Overs lead. An under is used only when it clearly beats the overs, and it is flagged.
Nick's Notes never backs an under.

Usage
  python3 scripts/build_consensus.py --warroom warroom.json --week week.json --out consensus.json [--preview]
Never invents a number: every figure in the output comes from the input files.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import datetime as dt
import json
import sys
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
PERSONAS = ["professor", "alpha", "actuary", "coordinator", "nick_notes"]
NAMES = {
    "professor": "The Professor",
    "alpha": "Big Buck Hunter",
    "actuary": "The Actuary",
    "coordinator": "The Coordinator",
    "nick_notes": "Nick's Notes",
    "kong": "KONG",
}
STAT_LABEL = {
    "pass_yds": "passing yds", "pass_td": "passing TDs", "completions": "completions", "pass_att": "pass attempts",
    "rush_yds": "rushing yds", "rush_att": "rush attempts", "rec_yds": "receiving yds", "receptions": "receptions",
    "rush_rec_yds": "rush + rec yds", "anytime_td": "anytime TD", "interceptions": "interceptions",
}
OVER_SIDES = {"over", "yes"}


def dec(price):
    if price is None:
        return None
    price = float(price)
    return 1 + price / 100 if price > 0 else 1 + 100 / abs(price)


def book_code(b):
    b = str(b or "").strip().lower()
    if b.startswith("draft") or b == "dk":
        return "DK"
    if b.startswith("fan") or b == "fd":
        return "FD"
    return str(b or "").upper()


def american(d):
    if d is None or d <= 1:
        return None
    return round((d - 1) * 100) if d >= 2 else round(-100 / (d - 1))


def fmt_price(p):
    if p is None:
        return "n/a"
    p = int(round(p))
    return f"+{p}" if p > 0 else str(p)


def parse_iso(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def ct_stamp(t):
    t = t.astimezone(CT)
    h = t.strftime("%I").lstrip("0")
    return f"{t.strftime('%a %b')} {t.day}, {h}:{t.strftime('%M %p')} CT"


def market_label(stat, side, line):
    lab = STAT_LABEL.get(stat, stat.replace("_", " "))
    if stat == "anytime_td":
        return "anytime TD" if side in OVER_SIDES else "no TD"
    word = "Over" if side in OVER_SIDES else "Under"
    ln = ("%g" % line) if isinstance(line, (int, float)) else str(line)
    return f"{word} {ln} {lab}"


class Pool:
    def __init__(self):
        self.items = {}

    def add(self, *, player, team, game, stat, line, side, persona, price=None, book=None, p=None, ev=None,
            sim_mean=None, dvp=None, source=""):
        side = (side or "").lower()
        if side == "yes":
            side = "over"
        if side == "no":
            side = "under"
        if side not in ("over", "under"):
            return
        if persona == "nick_notes" and side == "under":
            return  # Nick's Notes stays over-side only
        key = (player, stat, float(line) if line is not None else None, side)
        it = self.items.get(key)
        if it is None:
            it = self.items[key] = {
                "player": player, "team": team, "game": game, "stat": stat, "line": key[2], "side": side,
                "backers": set(), "kong": False, "p": [], "ev": [], "sim_mean": sim_mean, "dvp": dvp,
                "listed": set(), "sources": set(),
            }
        if persona in PERSONAS:
            it["backers"].add(persona)
        elif persona == "kong":
            it["kong"] = True
        if p is not None:
            it["p"].append(float(p))
        if ev is not None:
            it["ev"].append(float(ev))
        if price is not None and book:
            it["listed"].add((book_code(book), float(price), key[2]))
        if sim_mean is not None and it["sim_mean"] is None:
            it["sim_mean"] = sim_mean
        if dvp and not it["dvp"]:
            it["dvp"] = dvp
        if source:
            it["sources"].add(source)


def collect(wr, now):
    pool = Pool()
    games = {}
    bp = (wr.get("bot_parlays") or {}).get("games") or {}
    for g, v in bp.items():
        ko = parse_iso(v.get("kickoff"))
        games[g] = {"kickoff": ko, "kickoff_ct": v.get("kickoff_ct")}
        for persona, entry in (v.get("entries") or {}).items():
            if not isinstance(entry, dict):
                continue
            for leg in entry.get("legs") or []:
                pool.add(player=leg.get("player"), team=leg.get("team"), game=g, stat=leg.get("stat"),
                         line=leg.get("line"), side=leg.get("side"), persona=persona, price=leg.get("price"),
                         book=leg.get("book"), p=leg.get("p"), ev=leg.get("ev"), sim_mean=leg.get("sim_mean"),
                         dvp=(leg.get("dvp") or {}).get("note"), source="bot_parlays")
    # Picks of the Week
    for persona, pk in (wr.get("picks_of_week") or {}).items():
        if not isinstance(pk, dict) or not pk.get("player"):
            continue
        pool.add(player=pk.get("player"), team=pk.get("team"), game=pk.get("game"), stat=pk.get("stat"),
                 line=pk.get("line"), side=pk.get("side"), persona=persona, price=pk.get("price"),
                 book=pk.get("book"), p=pk.get("p"), ev=pk.get("ev"), sim_mean=pk.get("sim_mean"),
                 source="picks_of_week")
    # Debated props: a persona backs the side it takes a stance on.
    for row in wr.get("props") or []:
        pk = row.get("packet") or {}
        chosen = (pk.get("chosen_side") or "").lower()
        for persona, info in (row.get("personas") or {}).items():
            st = (info.get("stance") or "").lower()
            if st in ("over", "yes"):
                side = "over"
            elif st in ("under", "no"):
                side = "under"
            else:
                continue
            price = None
            if side == chosen or (chosen == "yes" and side == "over"):
                price = pk.get("chosen_price")
            elif side == "over":
                price = pk.get("over_price")
            else:
                price = pk.get("under_price")
            p_side = info.get("p")
            # persona p is its probability for the debated side; flip when it backs the other side
            if p_side is not None and chosen in ("under", "no") and side == "over":
                p_side = 1 - float(p_side)
            elif p_side is not None and chosen in ("over", "yes") and side == "under":
                p_side = 1 - float(p_side)
            pool.add(player=pk.get("player"), team=pk.get("team"), game=pk.get("game"), stat=pk.get("stat"),
                     line=pk.get("line"), side=side, persona=persona, price=price, book=pk.get("book"),
                     p=p_side, ev=None, sim_mean=pk.get("sim_mean"), dvp=(pk.get("dvp") or {}).get("note"),
                     source="props")
    return pool, games


def shop(week, it):
    """Best DK/FD offer for this side. Returns dict or None."""
    if not week:
        return None
    pl = None
    for p in week.get("players") or []:
        if p.get("name") == it["player"] and (not it.get("team") or p.get("team") == it["team"]):
            pl = p
            break
    if not pl:
        return None
    st = (pl.get("stats") or {}).get(it["stat"])
    if not isinstance(st, dict):
        return None
    offers = []
    books = st.get("books") or {}
    for b, label in (("dk", "DK"), ("fd", "FD")):
        o = books.get(b)
        if not isinstance(o, dict):
            continue
        line = o.get("line")
        if it["stat"] == "anytime_td":
            price = o.get("yes")
        else:
            price = o.get("over") if it["side"] == "over" else o.get("under")
        if price is None:
            continue
        offers.append({"book": label, "line": line, "price": price})
    if not offers:
        return None
    target = it["line"]
    same = [o for o in offers if o["line"] is not None and target is not None and abs(float(o["line"]) - target) < 1e-9]
    better_line = []
    for o in offers:
        if o["line"] is None or target is None:
            continue
        if it["side"] == "over" and float(o["line"]) < target:
            better_line.append(o)
        if it["side"] == "under" and float(o["line"]) > target:
            better_line.append(o)
    pick = None
    note = None
    if same:
        pick = max(same, key=lambda o: dec(o["price"]))
    if better_line:
        # A better line for this side beats a price edge at the same line.
        bl = sorted(better_line, key=lambda o: (float(o["line"]) if it["side"] == "over" else -float(o["line"]), -dec(o["price"])))[0]
        if pick is None or True:
            note = f"{bl['book']} hangs {('%g' % bl['line'])} ({fmt_price(bl['price'])})"
            if pick is None:
                pick = bl
    if pick is None:
        return {"offers": offers, "note": note}
    return {"offers": offers, "book": pick["book"], "line": pick["line"], "price": pick["price"], "note": note,
            "same_line": bool(same)}


def score(it, shopped):
    n = len(it["backers"])
    p = sum(it["p"]) / len(it["p"]) if it["p"] else None
    ev = sum(it["ev"]) / len(it["ev"]) if it["ev"] else None
    if ev is None and p is not None and it["listed"]:
        best = max(dec(x[1]) for x in it["listed"])
        ev = p * best - 1
    s = 1.0 * n
    if ev is not None:
        s += 4.0 * max(-0.25, min(ev, 0.40))
    if p is not None:
        s += 2.0 * (p - 0.5)
    # line value: reward the best price being better than the listed one
    lv = 0.0
    if shopped and shopped.get("price") is not None and it["listed"]:
        listed_best = max(dec(x[1]) for x in it["listed"])
        if shopped.get("same_line"):
            lv = max(0.0, dec(shopped["price"]) - listed_best) * 5
        if shopped.get("note") and shopped.get("line") is not None and it["line"] is not None and float(shopped["line"]) != it["line"]:
            lv += 0.15
    s += lv
    if it["kong"]:
        s += 0.1
    return s, n, p, ev


def build(wr, week, now, preview=False, guard=None, guard_log=None):
    pool, games = collect(wr, now)
    started = {g for g, v in games.items() if v["kickoff"] and v["kickoff"] <= now}
    # games not in bot_parlays: use week file kickoffs
    if week:
        for g in week.get("games") or []:
            ko = parse_iso(g.get("kickoff"))
            games.setdefault(g.get("id"), {"kickoff": ko, "kickoff_ct": g.get("kickoff_ct")})
            if ko and ko <= now:
                started.add(g.get("id"))
    injured = {}
    if week:
        for p in week.get("players") or []:
            st = (p.get("injury_status") or "").lower()
            if st in ("out", "injured reserve", "ir", "doubtful"):
                injured[p.get("name")] = p.get("injury_status")

    cands = []
    for key, it in pool.items.items():
        if it["game"] in started:
            continue
        if it["player"] in injured:
            continue
        if not it["backers"]:
            continue
        if guard is not None:
            price = None
            if it["listed"]:
                price = max(it["listed"], key=lambda x: dec(x[1]))[1]
            res = guard.evaluate(player=it["player"], stat=it["stat"], side=it["side"], line=it["line"],
                                 price=price, sim_mean=it.get("sim_mean"),
                                 p=(sum(it["p"]) / len(it["p"])) if it["p"] else None,
                                 ev=(sum(it["ev"]) / len(it["ev"])) if it["ev"] else None,
                                 spot="consensus", featured=True)
            if res["action"] == "pulled":
                if guard_log is not None:
                    guard_log.append({"where": "War Room Consensus candidate", "player": it["player"], "stat": it["stat"],
                                      "side": it["side"], "line": it["line"], "action": "pulled",
                                      "why": " | ".join(res["reasons"]), "game": it["game"],
                                      "personas": sorted(it["backers"])})
                continue
        sh = shop(week, it)
        s, n, p, ev = score(it, sh)
        cands.append({**it, "score": s, "n": n, "p_avg": p, "ev_avg": ev, "shop": sh})

    overs = sorted([c for c in cands if c["side"] == "over"], key=lambda c: -c["score"])
    unders = sorted([c for c in cands if c["side"] == "under"], key=lambda c: -c["score"])

    def select(ranked, k, used_games, used_players, allow_same_game):
        out = []
        for c in ranked:
            if len(out) >= k:
                break
            if c["player"] in used_players:
                continue
            if not allow_same_game and c["game"] in used_games:
                continue
            out.append(c)
            used_games.add(c["game"])
            used_players.add(c["player"])
        return out

    used_games, used_players = set(), set()
    legs = select(overs, 5, used_games, used_players, False)
    if len(legs) < 5:
        legs += select(overs, 5 - len(legs), used_games, used_players, True)
    # Unders only if one clearly carries the edge: backed by 3+ personas and EV at least 5 points
    # better than the weakest over selected. At most one under.
    if unders and legs:
        u = unders[0]
        weakest = min(legs, key=lambda c: c["score"])
        if u["n"] >= 3 and (u["ev_avg"] or -1) >= (weakest["ev_avg"] or 0) + 0.05 and u["score"] > weakest["score"] + 1.0:
            legs[legs.index(weakest)] = u
    legs.sort(key=lambda c: -c["score"])

    out_legs = []
    combined = 1.0
    joint = 1.0
    for c in legs:
        sh = c["shop"] or {}
        book, price, line = None, None, c["line"]
        if sh.get("price") is not None:
            book, price = sh["book"], sh["price"]
            if sh.get("line") is not None:
                line = sh["line"]
        elif c["listed"]:
            b, pr, ln = max(c["listed"], key=lambda x: dec(x[1]))
            book, price = b, pr
        d = dec(price)
        if d:
            combined *= d
        if c["p_avg"] is not None:
            joint *= c["p_avg"]
        backers = [NAMES[x] for x in PERSONAS if x in c["backers"]]
        why_bits = [f"{c['n']} of 5 personas back it"]
        if c["p_avg"] is not None:
            why_bits.append(f"model {round(c['p_avg'] * 100)}%")
        if c["ev_avg"] is not None:
            why_bits.append(f"EV {c['ev_avg'] * 100:+.1f}%")
        if c["sim_mean"] is not None and c["line"] is not None and c["stat"] != "anytime_td":
            why_bits.append(f"sim avg {c['sim_mean']} vs {('%g' % c['line'])}")
        if sh.get("note"):
            why_bits.append(sh["note"])
        out_legs.append({
            "player": c["player"], "team": c["team"], "game": c["game"],
            "kickoff_ct": (games.get(c["game"]) or {}).get("kickoff_ct"),
            "market": market_label(c["stat"], c["side"], line)[:1].upper() + market_label(c["stat"], c["side"], line)[1:], "stat": c["stat"],
            "line": line, "posted_line": c["line"], "side": c["side"], "under": c["side"] == "under",
            "book": book, "odds": int(round(price)) if price is not None else None,
            "books": [{"book": o["book"], "line": o["line"], "price": o["price"]} for o in sh.get("offers", [])],
            "personas": backers, "persona_count": c["n"], "kong_backs": c["kong"],
            "model_p": round(c["p_avg"], 4) if c["p_avg"] is not None else None,
            "ev": round(c["ev_avg"], 4) if c["ev_avg"] is not None else None,
            "sim_mean": c["sim_mean"], "dvp": c["dvp"], "score": round(c["score"], 3),
            "why": "; ".join(why_bits) + ".",
        })

    transcript = make_transcript(out_legs, overs, unders)
    comb_am = american(combined) if len(out_legs) == 5 else None
    gen = now.astimezone(dt.timezone.utc).replace(microsecond=0)
    return {
        "title": "War Room Consensus",
        "season": wr.get("season"), "week": wr.get("week"),
        "generated_at": gen.isoformat().replace("+00:00", "Z"),
        "generated_at_ct": ct_stamp(now),
        "source_warroom_generated_at": wr.get("generated_at"),
        "preview": bool(preview),
        "label": "Preview: built from today's slate" if preview else f"Week {wr.get('week')} consensus",
        "next_drop": "Thursdays 6:00 PM CT",
        "legs": out_legs,
        "combined_decimal": round(combined, 3) if out_legs else None,
        "combined_odds": comb_am,
        "combined_odds_label": fmt_price(comb_am) if comb_am is not None else None,
        "model_joint_p": round(joint, 4) if out_legs and all(l["model_p"] is not None for l in out_legs) else None,
        "has_under": any(l["under"] for l in out_legs),
        "price_note": "Combined odds multiply the best single-leg prices. Books price same-game legs lower; these legs come from different games." if len({l['game'] for l in out_legs}) == len(out_legs) else "Combined odds multiply the best single-leg prices. Some legs share a game, so the book's parlay price will be lower.",
        "transcript": transcript,
        "method": "Pool of every persona's Bot Parlay legs, Picks of the Week and debate stances. Score = persona agreement + model EV and probability + DK/FD line value. Different games preferred. Overs lead.",
    }


def tl(market):
    return market[:1].lower() + market[1:] if not market.startswith("Anytime") else "anytime TD"


def make_transcript(legs, overs, unders):
    if not legs:
        return ["The War Room found no open props to vote on."]
    lines = []
    top = legs[0]
    lines.append({"who": top["personas"][0] if top["personas"] else "The Professor",
                  "line": f"{top['player']} {tl(top['market'])} is my opener. {top['persona_count']} of 5 of us have it on our cards."})
    if len(legs) > 1:
        b = legs[1]
        lines.append({"who": "The Actuary",
                      "line": f"Price it first. {b['player']} {tl(b['market'])} sits at {fmt_price(b['odds'])} on {b['book']}"
                              + (f", model {round(b['model_p'] * 100)}%." if b["model_p"] is not None else ".")})
    if len(legs) > 2:
        c = legs[2]
        lines.append({"who": "Big Buck Hunter",
                      "line": f"Give me {c['player']} {tl(c['market'])}. " + (f"EV {c['ev'] * 100:+.1f}% at {fmt_price(c['odds'])}." if c["ev"] is not None else f"{fmt_price(c['odds'])} on {c['book']}.")})
    if unders:
        u = unders[0]
        used = any(l["under"] for l in legs)
        lines.append({"who": "The Coordinator",
                      "line": (f"The under on {u['player']} made the card. It's tagged UNDER." if used
                               else f"I looked at the under on {u['player']} {STAT_LABEL.get(u['stat'], u['stat'])}. The overs hit harder, so the card stays on the over side.")})
    if len(legs) > 3:
        d = legs[3]
        nn = "Nick's Notes" in d["personas"]
        lines.append({"who": "Nick's Notes" if nn else "The Coordinator",
                      "line": (f"My notes back {d['player']} {tl(d['market'])}. Over side only." if nn
                               else f"{d['player']} {tl(d['market'])} fits the script. {d['persona_count']} of 5 agree.")})
    games = len({l["game"] for l in legs})
    lines.append({"who": "War Room",
                  "line": f"Agreed. {len(legs)} legs across {games} games. Consensus locked."})
    return lines[:6]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--warroom", required=True)
    ap.add_argument("--week")
    ap.add_argument("--out", required=True)
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--now", help="ISO time override for testing")
    ap.add_argument("--guard-data", help="folder with the week file; enables the sanity guard")
    ap.add_argument("--guard-report", help="guard.json to append consensus pulls to")
    a = ap.parse_args()
    wr = json.load(open(a.warroom))
    week = json.load(open(a.week)) if a.week else None
    now = parse_iso(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    guard = None
    guard_log = []
    if a.guard_data:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from hub.pick_guard import Form, Availability, Guard, espn_status
        form = Form(wr.get("season") or 2026, wr.get("week") or 1, Path(a.guard_data))
        guard = Guard(wr, week, form, Availability(week, wr, espn_status()), now)
    out = build(wr, week, now, a.preview, guard, guard_log)
    if guard is not None:
        out["sanity"] = {"checked": True, "candidates_pulled": len(guard_log)}
        if a.guard_report and Path(a.guard_report).exists():
            rep = json.loads(Path(a.guard_report).read_text())
            rep["picks"] = [r for r in rep.get("picks", []) if r.get("where") != "War Room Consensus candidate"]
            seen = set()
            for r in guard_log:
                k = (r["player"], r["stat"], r["line"])
                if k in seen:
                    continue
                seen.add(k)
                rep["picks"].append(r)
            rep["consensus_legs"] = [l["player"] for l in out["legs"]]
            rep["pulled"] = sum(1 for r in rep["picks"] if r["action"] == "pulled")
            Path(a.guard_report).write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    json.dump(out, open(a.out, "w"), indent=1, ensure_ascii=False)
    print(json.dumps({"legs": [(l["player"], l["market"], l["book"], l["odds"], l["persona_count"]) for l in out["legs"]],
                      "combined": out["combined_odds_label"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
