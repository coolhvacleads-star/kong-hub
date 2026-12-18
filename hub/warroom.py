"""War Room. Analysts, a two-round over/under debate, then risk and the head trader.

Every note has to cite fields that are already on the prop card. A number that
is not in that card is rejected and the call is retried. The model does not
browse. If GEMINI_API_KEY is unset, the last warroom.json is left in place.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from pathlib import Path

import requests

from hub.nfl_export import probs_from_quantiles
from hub.odds import devig_one_sided, devig_two_way, ev_per_unit, implied_prob
from hub.streaks import quarter_kelly
from hub.warroom_engines import calibrated

ROOT = Path(__file__).resolve().parents[1]
PWA_DATA = ROOT / "pwa" / "data"
CACHE_DIR = ROOT / "data" / "cache" / "warroom"

# Free tier on 13 Nov 2026: Flash-Lite for volume, 3.8 Flash for the desk.
# 3.1 Pro preview is not on the free tier. Search grounding is not used.
ANALYST_MODEL = "gemini-3.5-flash-lite"
DESK_MODEL = "gemini-3.8-flash"
FALLBACK_MODELS = ["gemini-2.5-flash", ANALYST_MODEL, "gemini-2.5-flash-lite"]
ANALYSTS = ("matchup", "market", "news", "sentiment")
MAX_PROPS = 12
MIN_EV = 0.04
MIN_AGREE = 3
MIN_POOLED = 0.53
MAX_STAKE = 1.0
MAX_GAME_UNITS = 1.5
THIN_STAKE = 0.03
MIN_INTERVAL = 5.0
CALL_TIMEOUT = 20.0          # hard cap per Gemini HTTP call, seconds
MAX_RETRIES = 2              # retries after the first attempt, across all models
BUDGET_SECONDS = 12 * 60     # whole War Room budget; past this, engine-only votes
BLOCKED_STATUS = {"O", "OUT", "IR", "D", "DOUBTFUL", "SUSP", "SUSPENDED", "INACTIVE", "PUP", "NFI", "RESERVE"}
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SHARP = (
    "You are a sharp NFL bettor, not a fan. Price beats opinion. "
    "Closing line value is the score that matters, and it is missing when the card says null. "
    "Fade a public overreaction only when a public or sharp field is present. "
    "Respect injuries, role changes, and trades that are on the card. "
    "Little or no history vs this opponent is neutral, never a reason to pass or veto; the sim already covers it. "
    "Two props in the same game are correlated; do not treat them as independent. "
    "Use only the JSON numbers you are given. If a field is null, say no data. "
    "Do not invent a stat, a price, a defender, or a weather reading. "
    "Every sentence that contains a number must cite the field name it came from, "
    "and that number must be the value of that field. "
    "Fundamentals: judge every edge against the no-vig fair probability, not the posted price. "
    "Better price at DraftKings or FanDuel is free money; worse price is a tax. "
    "Beating the closing line is the long-run proof of an edge. Size with fractional Kelly inside the caps. "
    "Small samples get shrunk toward the market. Same-game legs are correlated. "
    "Weather, injuries, role and snap share move volume before they move talent. Never promise a lock."
)

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def flatten_numbers(obj, prefix: str = "") -> dict[str, float]:
    found = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            number = _num(value)
            if number is not None:
                found[path] = number
            elif isinstance(value, (dict, list)):
                found.update(flatten_numbers(value, path))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            path = f"{prefix}.{index}"
            number = _num(value)
            if number is not None:
                found[path] = number
            elif isinstance(value, (dict, list)):
                found.update(flatten_numbers(value, path))
    return found


def _allowed(values: dict[str, float]) -> set[float]:
    allowed = {0.0, 1.0, 2.0, 3.0, 4.0}
    for value in values.values():
        allowed.add(round(value, 3))
        allowed.add(round(value, 2))
        allowed.add(round(value, 1))
        allowed.add(round(value, 0))
        if 0.0 <= value <= 1.5:
            allowed.add(round(value * 100, 1))
            allowed.add(round(value * 100, 0))
    return allowed


def path_exists(packet: dict, path: str) -> bool:
    cursor = packet
    for part in path.split("."):
        if isinstance(cursor, dict) and part in cursor:
            cursor = cursor[part]
        elif isinstance(cursor, list) and part.isdigit() and int(part) < len(cursor):
            cursor = cursor[int(part)]
        else:
            return False
    return True


def output_ok(packet: dict, body: dict, *, kind: str = "analyst") -> tuple[bool, str]:
    if not isinstance(body, dict):
        return False, "not an object"
    if kind == "polish":
        from hub.warroom_explain import polish_ok
        return (True, "") if polish_ok(str(packet.get("draft") or ""), body.get("text")) else (False, "polish added a number")
    note = str(body.get("note") or "")
    cites = body.get("cites") if isinstance(body.get("cites"), list) else []
    values = flatten_numbers(packet)
    allowed = _allowed(values)
    for raw in _NUMBER.findall(note):
        number = float(raw)
        if not any(abs(number - item) <= 0.06 for item in allowed):
            return False, f"number {raw} is not on the card"
    for cite in cites:
        if not isinstance(cite, str) or not path_exists(packet, cite):
            return False, f"cite {cite} is not a field"
    if kind == "analyst" and body.get("stance") not in {"over", "under", "yes", "pass"}:
        return False, "stance missing"
    if kind == "risk" and body.get("verdict") not in {"allow", "veto"}:
        return False, "risk verdict missing"
    if kind == "trader":
        if body.get("verdict") not in {"BET", "PASS"} or body.get("side") not in {"over", "under", "yes", "pass"}:
            return False, "trader verdict missing"
        confidence = body.get("confidence")
        if not isinstance(confidence, (int, float)) or not 0 <= float(confidence) <= 1:
            return False, "confidence is not a probability"
    if kind == "devil" and body.get("hold") not in {True, False}:
        return False, "devil hold missing"
    return True, ""


def select_props(payload: dict, limit: int = MAX_PROPS) -> list[dict]:
    """Highest sim edge first. A prop needs a line and at least one price."""
    games = {game["id"]: game for game in payload.get("games") or []}
    rows = []
    for player in payload.get("players") or []:
        if blocked(player):
            continue
        game = games.get(player.get("game")) or {}
        if game.get("completed"):
            continue
        for stat, block in (player.get("stats") or {}).items():
            if not block.get("board"):
                continue
            line = 0.5 if stat == "anytime_td" else block.get("line")
            if line is None:
                continue
            if block.get("over") is None and block.get("under") is None:
                continue
            card = build_packet(player, stat, block, game, _alpha_form(payload, player.get("name"), stat))
            if card.get("ev") is None:
                continue
            if not _sane(card, player):
                continue
            rows.append(card)
    rows.sort(key=lambda row: (row.get("cal_ev") is not None, row.get("cal_ev") if row.get("cal_ev") is not None else row["ev"]), reverse=True)
    return rows[:limit]


MAX_SANE_EV = 0.5


def blocked(player: dict) -> bool:
    """Lockdown backstop. The payload is already filtered by lockdown_names(); this never lets one through."""
    status = str(player.get("injury_status") or "").strip().upper()
    if status in BLOCKED_STATUS:
        return True
    note = str(player.get("injury_note") or "").lower()
    return any(word in note for word in ("injured reserve", "suspend", "doubtful", "ruled out", "inactive"))


def _sane(card: dict, player: dict) -> bool:
    """Drop props where the sim is plainly broken. A sharp desk never bets a 99% or a 270% edge."""
    p = card.get("sim_p_side")
    if p is None or p >= 0.97 or p <= 0.03:
        return False
    if (card.get("ev") or 0) > MAX_SANE_EV:
        return False
    if player.get("pos") == "QB":
        ptd = ((player.get("stats") or {}).get("pass_td") or {}).get("mean")
        if ptd is not None and float(ptd) <= 0.05 and card.get("stat") in {"pass_td", "pass_yds", "completions", "pass_att", "anytime_td"}:
            return False
    return True


_FORM_CACHE: dict = {}


def _alpha_form(payload: dict, name: str, stat: str):
    """(last-3 avg, season avg, games) for Big Buck Hunter. The database in a full run, the saved copy otherwise."""
    key = (payload.get("season"), payload.get("week"))
    if key not in _FORM_CACHE:
        form: dict = {}
        try:
            from hub import bot_parlays
            form = bot_parlays.load_form(int(key[0]), int(key[1])) or bot_parlays._saved_form(PWA_DATA, key[0], key[1])
        except Exception:
            form = {}
        _FORM_CACHE[key] = form or {}
    row = (_FORM_CACHE[key].get(name) or {}).get(stat)
    return tuple(row) if row else None


def build_packet(player: dict, stat: str, block: dict, game: dict, form: dict | None = None) -> dict:
    line = 0.5 if stat == "anytime_td" else float(block["line"])
    if stat == "anytime_td":
        mean = block.get("mean")
        sim_over = None if mean is None else (1 - math.exp(-mean) if mean < 0.15 else probs_from_quantiles(block.get("q") or [], 0.5)["p_over"])
    else:
        scored = probs_from_quantiles(block.get("q") or [], line)
        sim_over = scored["p_over"]
    over_price = block.get("over")
    under_price = block.get("under")
    side = "yes" if stat == "anytime_td" else ("under" if block.get("board_side") == "under" else "over")
    price = over_price if side in {"over", "yes"} else under_price
    if price is None:
        price = over_price if over_price is not None else under_price
        side = "over" if over_price is not None else "under"
    novig = _novig(over_price, under_price, side)
    raw_over = sim_over
    learn_w = None
    try:
        from hub.learning import adjust_over
        nv_over = _novig(over_price, under_price, "over") if over_price is not None and under_price is not None else None
        sim_over, learn_w = adjust_over(stat, sim_over, nv_over)
    except Exception:
        sim_over, learn_w = raw_over, None
    sim_side = sim_over if side in {"over", "yes"} else (None if sim_over is None else 1 - sim_over)
    raw_side = raw_over if side in {"over", "yes"} else (None if raw_over is None else 1 - raw_over)
    ev = None if sim_side is None or price is None else round(ev_per_unit(sim_side, int(price)), 4)
    team = player.get("team")
    own, opp = _edges(game, team)
    splits = player.get("splits") or {}
    market_name = "receiving" if stat in {"rec_yds", "receptions", "rec_td"} else "rushing" if stat.startswith("rush") else "vs_opp"
    versus = (splits.get(market_name) or {}).get("vs_opp") or splits.get("vs_opp") or {}
    per_game = versus.get("per_game") if isinstance(versus, dict) else None
    vs_games = versus.get("games") if isinstance(versus, dict) else None
    prior = float(novig) if isinstance(novig, (int, float)) else 0.5
    cal_p = None if sim_side is None else calibrated(sim_side, vs_games, 6, prior)
    cal_ev = None if cal_p is None or price is None else round(ev_per_unit(cal_p, int(price)), 4)
    weather = game.get("weather") if isinstance(game.get("weather"), dict) else {}
    return {
        "id": f"{player.get('name')}|{stat}|{line}",
        "player": player.get("name"),
        "team": team,
        "opp": player.get("opp"),
        "game": player.get("game"),
        "pos": player.get("pos"),
        "stat": stat,
        "line": line,
        "book": block.get("book"),
        "over_price": over_price,
        "under_price": under_price,
        "chosen_side": side,
        "chosen_price": price,
        "sim_mean": block.get("mean"),
        "sim_p_over": None if sim_over is None else round(float(sim_over), 4),
        "sim_p_side": None if sim_side is None else round(float(sim_side), 4),
        "sim_p_raw": None if raw_side is None else round(float(raw_side), 4),
        "learn_w": learn_w,
        "ev": ev,
        "cal_p": None if cal_p is None else round(cal_p, 4),
        "cal_ev": cal_ev,
        "novig": None if novig is None else round(novig, 4),
        "vs_opp_games": vs_games,
        "vs_opp": per_game if isinstance(per_game, dict) else None,
        "dvp": player.get("dvp") if isinstance(player.get("dvp"), dict) else None,
        "ol_edge": own,
        "opp_ol_edge": opp,
        "proj_targets": player.get("proj_targets"),
        "proj_carries": player.get("proj_carries"),
        "injury_status": player.get("injury_status"),
        "move": player.get("move"),
        "teammates_out": player.get("out") or [],
        "wind_mph": weather.get("wind_mph"),
        "temp_f": weather.get("temp_f"),
        "precip_probability": weather.get("precip_probability"),
        "roof": game.get("roof"),
        "spread": game.get("spread") if game.get("spread") is not None else game.get("home_spread"),
        "total": game.get("total"),
        "defense_rank": player.get("defense") if isinstance(player.get("defense"), str) else None,
        # Big Buck Hunter (alpha): (last-3 avg, season avg, games) from nfl_player_weeks, and real listed alt prices when a feed has them.
        "form": None if not form else {"l3": form[0], "season": form[1], "games": form[2]},
        "alt_ladder": block.get("alt_ladder") if isinstance(block.get("alt_ladder"), list) else None,
        "books_note": _books_note(block, line),
        "public_tickets": None,
        "sharp_signal": None,
        **_market_context(player, stat, line, block, side, price),
        **_role_context(player, game),
        "other_book_price": None,
    }


_FIRST_SEEN: dict | None = None


def _first_seen() -> dict:
    """(player, stat) -> first pre-kick capture [line, over, under, at] from this week's pick archive."""
    global _FIRST_SEEN
    if _FIRST_SEEN is not None:
        return _FIRST_SEEN
    _FIRST_SEEN = {}
    try:
        latest = json.loads((PWA_DATA / "latest.json").read_text())
        arch = json.loads((PWA_DATA / f"pick-archive-{latest['season']}-w{int(latest['week']):02d}.json").read_text())
        for snap in (arch.get("board") or {}).values():
            for row in snap.get("rows") or []:
                f = row.get("f")
                if isinstance(f, list) and len(f) >= 3:
                    _FIRST_SEEN[(row.get("player"), row.get("stat"))] = f
    except Exception:
        pass
    return _FIRST_SEEN


def _implied(price):
    if price is None:
        return None
    price = float(price)
    return 100.0 / (price + 100.0) if price > 0 else -price / (-price + 100.0)


def _market_context(player: dict, stat: str, line: float, block: dict, side: str, price) -> dict:
    """Alpha's inputs: line/price movement since our first capture, and the best price across books."""
    out = {"line_move": None, "first_line": None, "best_price": None, "best_book": None}
    f = _first_seen().get((player.get("name"), stat))
    if f and f[0] is not None and stat != "anytime_td":
        over = side in {"over", "yes"}
        out["first_line"] = f[0]
        if float(f[0]) != float(line):
            # Line moved up = market moved toward the over. One step = 5% of the line (0.5 on 4.5 catches, 3 yds on 60.5).
            step = float(line) - float(f[0])
            steps = (1 if over else -1) * step / max(0.5, 0.05 * float(line))
            out["line_move"] = {"from": f[0], "to": line, "toward_steps": round(max(-3.0, min(3.0, steps)), 2), "kind": "line"}
        else:
            first = f[1] if over else f[2]
            a, b = _implied(first), _implied(price)
            if a is not None and b is not None and first != price:
                # One step = 2 implied-probability points of price move toward our side.
                out["line_move"] = {"from_price": first, "to_price": price, "toward_steps": round(max(-3.0, min(3.0, (b - a) * 50)), 2), "kind": "price"}
    books = block.get("books") if isinstance(block.get("books"), dict) else {}
    best = None
    for name, row in books.items():
        if not isinstance(row, dict) or row.get("line") is None or float(row["line"]) != float(line):
            continue
        cand = row.get("over") if side in {"over", "yes"} else row.get("under")
        if cand is None:
            continue
        if best is None or (_implied(cand) or 1) < (_implied(best[1]) or 1):
            best = (str(name).upper(), cand)
    if best:
        out["best_book"], out["best_price"] = best
    return out


def _role_context(player: dict, game: dict) -> dict:
    """Coordinator/Professor inputs: who is out on his team, how the vacated work was re-split, game script."""
    eng = game.get("engine") if isinstance(game.get("engine"), dict) else {}
    team = player.get("team")
    side_blob = None
    for key in ("home", "away"):
        blob = eng.get(key) if isinstance(eng.get(key), dict) else None
        if blob and blob.get("team") == team:
            side_blob = blob
    mine = None
    qb_out = False
    if side_blob:
        for row in side_blob.get("players") or []:
            if row.get("name") == player.get("name"):
                mine = row
            if row.get("pos") == "QB" and row.get("status") == "out" and int(row.get("depth") or 9) <= 1:
                qb_out = True
    vac_team = (side_blob or {}).get("vacuum") if side_blob else None
    vac = (mine or {}).get("vacuum") if mine else None
    home_spread = game.get("home_spread") if game.get("home_spread") is not None else game.get("spread")
    team_spread = None
    if isinstance(home_spread, (int, float)) and side_blob is not None:
        team_spread = float(home_spread) if eng.get("home") is side_blob else -float(home_spread)
    return {
        "vacuum": vac,
        "vacuum_n": None if not vac else vac.get("n"),
        "team_out_volume": None if not vac_team else vac_team.get("out"),
        "games_without": None if not vac_team else vac_team.get("games_without"),
        "pass_shift_hist": None if not vac_team else vac_team.get("pass_shift"),
        "qb1_out": qb_out,
        "team_spread": team_spread,
        **_locker_context(player),
    }


def _locker_context(player: dict) -> dict:
    """Light Locker Room Chatter on the card. A missing file is just empty fields."""
    blob = player.get("locker_room") if isinstance(player.get("locker_room"), dict) else None
    if not blob:
        try:
            from hub.locker_room import load_impacts, person_key, team_key
            impacts = load_impacts()
            key = f"{person_key(player.get('name') or '')}|{team_key(player.get('team'))}"
            blob = impacts.get(key) or impacts.get(person_key(player.get("name") or ""))
        except Exception:
            blob = None
    if not isinstance(blob, dict):
        return {"locker_score": None, "locker_mult": None, "locker_impact": None}
    return {
        "locker_score": blob.get("score"),
        "locker_mult": blob.get("usage_mult"),
        "locker_impact": blob.get("impact"),
    }


def _books_note(block: dict, line: float):
    books = block.get("books")
    if not isinstance(books, dict):
        return None
    bits = []
    for name, row in books.items():
        if isinstance(row, dict) and row.get("line") is not None:
            bits.append(f"{str(name).upper()} {row.get('line')}")
    if len(bits) < 2:
        return None
    return "I shopped it: " + " vs ".join(bits[:3])


def _novig(over_price, under_price, side: str):
    if over_price is not None and under_price is not None:
        over_p, under_p = devig_two_way(int(over_price), int(under_price))
        return over_p if side in {"over", "yes"} else under_p
    price = over_price if side in {"over", "yes"} else under_price
    if price is None:
        return None
    return devig_one_sided(int(price), 0.05)


def _edges(game: dict, team: str):
    engine = game.get("engine") or {}
    own = opp = None
    for key, other in (("away", "home"), ("home", "away")):
        side = engine.get(key) or {}
        if side.get("team") != team:
            continue
        foe = engine.get(other) or {}
        if side.get("madden_ol_pb") is not None and foe.get("madden_dl_pr") is not None:
            own = round(float(side["madden_ol_pb"]) - float(foe["madden_dl_pr"]), 2)
        if foe.get("madden_ol_pb") is not None and side.get("madden_dl_pr") is not None:
            opp = round(float(foe["madden_ol_pb"]) - float(side["madden_dl_pr"]), 2)
    return own, opp


def rules_note(role: str, packet: dict) -> dict:
    """Numbers-only stand-in used when Gemini is not called. It cannot invent."""
    side = packet.get("chosen_side") or "pass"
    if role == "sentiment" or packet.get("public_tickets") is None and role == "sentiment":
        return {"stance": "pass", "confidence": 0, "note": "no data", "cites": ["public_tickets"]}
    if role == "market":
        ev = packet.get("ev")
        if ev is None or packet.get("chosen_price") is None:
            return {"stance": "pass", "confidence": 0, "note": "no data", "cites": ["ev"]}
        stance = side if ev > MIN_EV else "pass"
        return {"stance": stance, "confidence": 0.55 if stance != "pass" else 0.4, "note": f"ev {ev} at {packet.get('chosen_price')}", "cites": ["ev", "chosen_price"]}
    if role == "news":
        if packet.get("injury_status") in {"O", "OUT", "IR"}:
            return {"stance": "pass", "confidence": 0.2, "note": "injury_status blocks the prop", "cites": ["injury_status"]}
        score = packet.get("locker_score")
        impact = packet.get("locker_impact")
        if score is not None:
            note = f"locker_score {score}"
            if impact:
                note += f"; locker_impact {impact}"
            return {"stance": side, "confidence": 0.52 if float(score) > 0 and side in {"over", "yes"} else 0.5, "note": note, "cites": ["locker_score", "locker_impact"]}
        return {"stance": side, "confidence": 0.5, "note": "no injury_status on the card", "cites": ["injury_status"]}
    if role == "matchup":
        games = packet.get("vs_opp_games")
        sim = packet.get("sim_p_side")
        novig = packet.get("novig")
        if sim is None or novig is None:
            return {"stance": "pass", "confidence": 0, "note": "no data", "cites": ["sim_p_side", "novig"]}
        stance = side if sim > novig else "pass"
        if not games or games < 4:
            # Little or no history vs this opponent is neutral, not a strike against the prop.
            return {"stance": stance, "confidence": 0.45, "note": f"sim_p_side {sim} novig {novig}; vs_opp_games {games or 0} is neutral", "cites": ["sim_p_side", "novig", "vs_opp_games"]}
        return {"stance": stance, "confidence": 0.55, "note": f"sim_p_side {sim} novig {novig} vs_opp_games {games}", "cites": ["sim_p_side", "novig", "vs_opp_games"]}
    return {"stance": "pass", "confidence": 0, "note": "no data", "cites": []}


def agree_count(notes: dict, side: str) -> int:
    count = 0
    for role in ANALYSTS:
        note = notes.get(role) or {}
        if note.get("note") == "no data" or note.get("stance") == "pass":
            continue
        if note.get("stance") == side:
            count += 1
    return count


def blend_prob(trader_p: float, sim_p: float) -> float:
    return round(0.5 * float(trader_p) + 0.5 * float(sim_p), 4)


def decide(packet: dict, notes: dict, trader: dict, risk: dict, devil: dict | None) -> dict:
    """Bet only when blended EV clears 3%, three analysts agree, and risk allows it."""
    side = trader.get("side") or packet.get("chosen_side")
    price = packet.get("over_price") if side in {"over", "yes"} else packet.get("under_price")
    if price is None and side == packet.get("chosen_side"):
        price = packet.get("chosen_price")
    sim = packet.get("sim_p_over") if side in {"over", "yes"} else (None if packet.get("sim_p_over") is None else round(1 - packet["sim_p_over"], 4))
    confidence = trader.get("confidence")
    reasons = []
    if trader.get("verdict") != "BET":
        reasons.append("trader passed")
    if not isinstance(confidence, (int, float)) or sim is None or price is None:
        reasons.append("missing price or probability")
        blended = None
        edge = None
    else:
        blended = blend_prob(float(confidence), float(sim))
        edge = round(ev_per_unit(blended, int(price)), 4)
        if edge <= 0:
            reasons.append("blended EV is not positive")
        elif edge <= MIN_EV:
            reasons.append("blended EV is 3% or less")
    agrees = agree_count(notes, side)
    if agrees < MIN_AGREE:
        reasons.append(f"analysts {agrees} of 4")
    if (risk or {}).get("verdict") == "veto":
        reasons.append("risk veto")
    if devil and devil.get("hold") is False:
        reasons.append("devil's advocate")
    stake = 0.0
    if not reasons and blended is not None and price is not None:
        stake = quarter_kelly(blended, int(price))
        if stake <= 0:
            reasons.append("quarter Kelly is 0")
            stake = 0.0
    verdict = "BET" if not reasons else "PASS"
    return {
        "verdict": verdict,
        "side": side,
        "price": price,
        "confidence": confidence,
        "blended_p": blended,
        "ev": edge,
        "agree": agrees,
        "stake": stake if verdict == "BET" else 0.0,
        "why": reasons[0] if reasons else "price, sim, and analysts clear the bar",
        "reasons": reasons,
    }


def cap_game_exposure(cards: list[dict], max_units: float = MAX_GAME_UNITS) -> None:
    used: dict[str, float] = {}
    ordered = sorted(cards, key=lambda row: row.get("decision", {}).get("ev") or -1, reverse=True)
    for card in ordered:
        decision = card.get("decision") or {}
        if decision.get("verdict") != "BET":
            continue
        game = card["packet"]["game"]
        stake = float(decision.get("stake") or 0)
        if used.get(game, 0) + stake > max_units:
            decision["verdict"] = "PASS"
            decision["stake"] = 0
            decision["reasons"] = list(decision.get("reasons") or []) + ["game exposure"]
            decision["why"] = "game exposure"
            continue
        used[game] = used.get(game, 0) + stake


def _score_block(chosen: list[dict]) -> dict:
    wins = sum(1 for row in chosen if row["result"] == "hit")
    losses = sum(1 for row in chosen if row["result"] == "miss")
    units = round(sum(row.get("units") or 0 for row in chosen), 2)
    count = wins + losses
    clv_rows = [row.get("clv") for row in chosen if row.get("clv") is not None]
    return {
        "n": count,
        "wins": wins,
        "losses": losses,
        "hit": None if not count else round(wins / count, 3),
        "units": units,
        "roi": None if not count else round(units / count, 3),
        "clv_n": len(clv_rows),
        "clv": None if not clv_rows else round(sum(clv_rows) / len(clv_rows), 3),
    }


def _review_packet(row: dict) -> dict:
    hit = row.get("hit_p")
    side = row.get("side") or "over"
    return {
        "stat": row.get("stat"),
        "chosen_side": side,
        "chosen_price": row.get("odds"),
        "sim_p_side": hit,
        "sim_p_over": hit if side in {"over", "yes"} else (None if hit is None else round(1 - float(hit), 4)),
        "ev": row.get("ev"),
        "novig": None if row.get("odds") is None else round(implied_prob(int(row["odds"])), 4),
        "vs_opp_games": None,
        "ol_edge": None,
        "wind_mph": None,
        "roof": None,
        "injury_status": None,
        "line": row.get("line"),
        "sim_mean": row.get("mean"),
        "game": row.get("game"),
        "id": f"{row.get('player')}|{row.get('stat')}|{row.get('line')}",
    }


def backtest_rules(rows: list[dict], brain: dict | None = None) -> dict:
    """Hold out Week 9. Weights are not updated on these rows."""
    from hub.warroom_brain import load_brain, weights_for
    from hub.warroom_engines import evaluate
    if brain is None:
        brain = load_brain(PWA_DATA / "warroom_brain.json")
    graded = [row for row in rows if row.get("result") in {"hit", "miss"} and row.get("odds") is not None]
    old = []
    v2 = []
    from hub.warroom_engines import PERSONAS
    brier = {key: 0.0 for key in PERSONAS}
    counted = 0
    for row in graded:
        ev = row.get("ev")
        hit = row.get("hit_p")
        if ev is not None and hit is not None and ev > MIN_EV and abs(float(hit) - 0.5) > 0.03:
            old.append(row)
        packet = _review_packet(row)
        engines = evaluate(packet)
        outcome = 1 if row["result"] == "hit" else 0
        for key, engine in engines.items():
            brier[key] += (engine["p"] - outcome) ** 2
        counted += 1
        card = _card(packet, engines, {}, brain, [])
        if card["decision"]["verdict"] == "BET":
            v2.append(row)
    plain = _score_block(graded)
    previous = _score_block(old)
    room = _score_block(v2)
    beats = room["n"] > 0 and room.get("roi") is not None and plain.get("roi") is not None and room["roi"] > plain["roi"]
    persona_brier = {key: None if not counted else round(brier[key] / counted, 4) for key in brier}
    return {
        "season": 2026,
        "week": 9,
        "held_out": True,
        "plain_sim": plain,
        "old_war_room": previous,
        "war_room": room,
        "persona_brier": persona_brier,
        "weights": {stat: weights_for(brain, stat) for stat in ("pass_yds", "rush_yds", "rec_yds", "receptions")},
        "beats_plain_sim": beats,
        "note": (
            "Week 9 is held out of the weight update. The v2 meeting ground did not beat the plain sim on ROI. CLV is null."
            if not beats else
            "Week 9 is held out of the weight update. The v2 meeting ground beat the plain sim on ROI. CLV is null."
        ),
    }


class BudgetExceeded(Exception):
    pass


class _HardTimeout(Exception):
    pass


def _alarm(_signum, _frame):
    raise _HardTimeout()


class GeminiClient:
    """REST client. The key stays in the header and is never written to a log or a file.

    Every call has a hard timeout, retries are bounded, and the whole client
    stops calling once the War Room budget is spent. It never raises: a failed
    call returns a fallback body and the engines carry the vote.
    """

    def __init__(self, key: str, *, sleep=time.sleep, post=None, min_interval: float = MIN_INTERVAL,
                 budget: float = BUDGET_SECONDS, timeout: float = CALL_TIMEOUT, retries: int = MAX_RETRIES):
        self._key = key
        self._sleep = sleep
        self._post = post or requests.post
        self._min_interval = min_interval
        self._timeout = timeout
        self._retries = retries
        self._last = 0.0
        self.started = time.monotonic()
        self.deadline = self.started + budget
        self.budget = budget
        self.calls = 0
        self.failures = 0
        self.used = {}
        self.dead = False

    def remaining(self) -> float:
        return self.deadline - time.monotonic()

    def over_budget(self) -> bool:
        return self.dead or self.remaining() <= 0

    def complete(self, *, model: str, system: str, packet: dict, kind: str = "analyst", retries: int | None = None) -> dict:
        if self.over_budget():
            return _fallback(kind, "budget")
        last_error = "empty"
        tries = 1 + (self._retries if retries is None else min(retries, self._retries))
        models = [model] + [m for m in FALLBACK_MODELS if m != model]
        attempt = 0
        hard_fails = 0
        while attempt < tries:
            m = models[min(attempt, len(models) - 1)]
            if self.over_budget():
                return _fallback(kind, "budget")
            self._throttle()
            attempt += 1
            try:
                body = self._guarded_call(m, system, packet, kind)
            except requests.HTTPError as exc:
                code = getattr(exc.response, "status_code", "?")
                last_error = f"{m} status {code}"
                if code in (401, 403):
                    self.dead = True  # bad key: stop calling for the rest of the run
                    break
                self._backoff(attempt)
                continue
            except (requests.RequestException, _HardTimeout, TimeoutError) as exc:
                last_error = f"{m} {type(exc).__name__}"[:80]
                hard_fails += 1
                self._backoff(attempt)
                continue
            except Exception as exc:  # bad JSON or a shape we did not expect
                last_error = f"bad json {type(exc).__name__}"
                continue
            body = _normalize(body, kind)
            ok, reason = output_ok(packet, body, kind=kind)
            if ok:
                self.used[m] = self.used.get(m, 0) + 1
                return body
            last_error = reason
        self.failures += 1
        if self.failures >= 12 and not self.used:
            self.dead = True  # Gemini is down tonight; stop paying the wait
        return _fallback(kind, last_error)

    def _backoff(self, attempt: int) -> None:
        wait = min(8.0, 2.0 * 2 ** (attempt - 1))
        if self.remaining() > wait:
            self._sleep(wait)

    def _guarded_call(self, model: str, system: str, packet: dict, kind: str) -> dict:
        """requests' timeout is per socket read; SIGALRM caps the whole call in the main thread."""
        import signal
        import threading
        cap = max(1, int(min(self._timeout + 5, max(1.0, self.remaining()))))
        if threading.current_thread() is not threading.main_thread() or not hasattr(signal, "SIGALRM"):
            return self._call(model, system, packet, kind)
        previous = signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(cap)
        try:
            return self._call(model, system, packet, kind)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)

    def _throttle(self) -> None:
        wait = self._min_interval - (time.monotonic() - self._last)
        if wait > 0:
            self._sleep(wait)
        self._last = time.monotonic()
        self.calls += 1

    def _call(self, model: str, system: str, packet: dict, kind: str = "analyst") -> dict:
        response = self._post(
            ENDPOINT.format(model=model),
            headers={"x-goog-api-key": self._key, "content-type": "application/json"},
            json={
                "systemInstruction": {"parts": [{"text": SHARP + " " + system + " " + SCHEMA[kind]}]},
                "contents": [{"role": "user", "parts": [{"text": json.dumps(packet)}]}],
                "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
            },
            timeout=(5, self._timeout),
        )
        if response.status_code in {429, 500, 502, 503, 504}:
            raise requests.RequestException(f"status {response.status_code}")
        response.raise_for_status()
        data = response.json()
        text = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}])[0].get("text") or ""
        text = text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
        return json.loads(text)


SCHEMA = {
    "analyst": 'Reply with one JSON object only: {"stance": "over" | "under" | "yes" | "pass", "note": "<two short sentences>", "cites": ["<field names from the card>"]}.',
    "risk": 'Reply with one JSON object only: {"verdict": "allow" | "veto", "note": "<two short sentences>", "cites": ["<field names>"]}.',
    "trader": 'Reply with one JSON object only: {"verdict": "BET" | "PASS", "side": "over" | "under" | "yes" | "pass", "confidence": <number 0 to 1>, "note": "<two short sentences>", "cites": ["<field names>"]}.',
    "polish": 'Rewrite the draft field in plain, punchy first person for a bettor. Keep every number exactly as written and add no new number, stat, or fact. Keep the Risk sentence. Reply with one JSON object only: {"text": "<rewritten draft>"}.',
    "devil": 'Reply with one JSON object only: {"hold": true | false, "note": "<two short sentences>", "cites": ["<field names>"]}.',
}


def _normalize(body, kind: str):
    if isinstance(body, list) and body and isinstance(body[0], dict):
        body = body[0]
    if not isinstance(body, dict):
        return body
    body = dict(body)
    for field in ("stance", "side"):
        if isinstance(body.get(field), str):
            body[field] = body[field].strip().lower()
    if isinstance(body.get("verdict"), str):
        v = body["verdict"].strip()
        body["verdict"] = v.upper() if kind == "trader" else v.lower()
    if kind == "analyst" and "stance" not in body:
        for alt in ("lean", "side", "position", "recommendation"):
            if isinstance(body.get(alt), str) and body[alt].strip().lower() in {"over", "under", "yes", "pass"}:
                body["stance"] = body[alt].strip().lower()
                break
    if isinstance(body.get("hold"), str):
        body["hold"] = body["hold"].strip().lower() == "true"
    if isinstance(body.get("cites"), list):
        body["cites"] = [c for c in body["cites"] if isinstance(c, str)]
    return body


def _fallback(kind: str, reason: str) -> dict:
    note = "no data"
    if kind == "risk":
        return {"verdict": "veto", "note": note, "cites": [], "error": reason}
    if kind == "trader":
        return {"verdict": "PASS", "side": "pass", "confidence": 0, "note": note, "cites": [], "error": reason}
    if kind == "devil":
        return {"hold": False, "note": note, "cites": [], "error": reason}
    if kind == "polish":
        return {"text": None, "error": reason}
    return {"stance": "pass", "note": note, "cites": [], "error": reason}


def _ask(client, cache: dict, packet: dict, role: str, system: str, model: str, kind: str = "analyst") -> dict:
    # Parlay vote packets must set id; fall back so a missing key cannot kill the desk.
    key = f"{packet.get('id') or packet.get('stat') or 'card'}|{role}"
    if cache is not None and key in cache:
        return cache[key]
    try:
        body = client.complete(model=model, system=system, packet=packet, kind=kind)
    except Exception as exc:  # one bad call never kills the run
        body = _fallback(kind, f"client {type(exc).__name__}")
    if not isinstance(body, dict):
        body = _fallback(kind, "not an object")
    if not body.get("error") and cache is not None:
        cache[key] = body
    return body


def polish(client, cache, draft: str, ident: str) -> str:
    """Optional Gemini polish of a template why. Any failure keeps the template."""
    if client is None or not draft or (hasattr(client, "over_budget") and client.over_budget()):
        return draft
    import hashlib
    ident = ident + "|" + hashlib.sha1(draft.encode()).hexdigest()[:10]
    body = _ask(client, cache, {"id": ident, "draft": draft}, "polish", "You edit betting notes.", ANALYST_MODEL, "polish")
    text = body.get("text") if isinstance(body, dict) else None
    return text.strip() if isinstance(text, str) and text.strip() and not body.get("error") else draft


def _brain_for(data: Path):
    from hub.warroom_brain import fresh, load_brain, save_brain, seed_from_weeks
    path = data / "warroom_brain.json"
    try:  # Weights are earned: refit from the graded pre-kick board whenever a new week is graded.
        from hub import persona_grades
        persona_grades.ensure(data)
    except Exception as exc:
        print(f"persona grades skipped: {exc}")
    brain = load_brain(path)
    if brain.get("weights"):
        return brain
    db = ROOT / "data" / "kong.db"
    if db.exists():
        from hub.db import connect
        brain = seed_from_weeks(connect(db))
        save_brain(path, brain)
        return brain
    return fresh()


def _card(packet: dict, engines: dict, voices: dict, brain: dict, debate: list, trader: dict | None = None) -> dict:
    from hub.warroom_brain import record_line, weights_for
    from hub.warroom_engines import CONSENSUS_KEYS, PERSONAS, log_odds_pool
    weights = weights_for(brain, packet.get("stat") or "")
    pooled, spread = log_odds_pool(engines, weights)
    price = packet.get("chosen_price")
    side = packet.get("chosen_side")
    edge = None if price is None else round(ev_per_unit(pooled, int(price)), 4)
    agree = sum(1 for key, engine in engines.items() if key in CONSENSUS_KEYS and engine.get("stance") == side)
    reasons = []
    if not engines["actuary"].get("clears"):
        reasons.append("lower bound is a loser")
    if edge is None:
        reasons.append("missing price or probability")
    elif edge < MIN_EV:
        reasons.append("calibrated EV is under 4%")
    if pooled < MIN_POOLED:
        reasons.append("consensus is not strong enough")
    clears = not reasons
    haircut = max(0.35, 1.0 - spread)
    stake = round(quarter_kelly(pooled, int(price)) * haircut, 2) if clears and price is not None else 0.0
    if clears and stake <= 0:
        reasons.append("quarter Kelly is 0")
        clears = False
    decision = {
        "verdict": "BET" if clears else "PASS",
        "side": side,
        "price": price,
        "confidence": pooled,
        "blended_p": pooled,
        "ev": edge,
        "spread": spread,
        "agree": agree,
        "stake": stake if clears else 0.0,
        "thin": False,
        "why": "meeting ground" if clears else reasons[0],
        "reasons": reasons,
    }
    from hub.warroom_explain import persona_why
    personas = {}
    for key, engine in engines.items():
        voice = voices.get(key) or {}
        if voice.get("error") or voice.get("note") == "no data":
            voice = {}
        try:
            why = persona_why(key, engine, packet)
        except Exception:
            why = f"I lean {engine.get('stance')} at {engine.get('p')}. " + str(engine.get("note") or "")
        personas[key] = {
            "name": PERSONAS[key]["name"],
            "personality": PERSONAS[key]["personality"],
            "p": engine["p"],
            "lo": engine.get("lo"),
            "hi": engine.get("hi"),
            "edge_lo": engine.get("edge_lo"),
            "delta": engine.get("delta"),
            "motto": PERSONAS[key].get("motto"),
            "stance": engine["stance"],
            "quote": voice.get("note") or engine.get("note"),
            "why": why,
            "weight": weights.get(key),
            "record": record_line(brain, key),
            "lesson": ((brain.get("lessons") or {}).get(key) or [""])[0],
            **{k: engine[k] for k in ("pick_side", "pick_price", "pick_p", "pick_ev", "alt", "proj", "brief", "small_stake") if k in engine},
        }
    card = {
        "packet": _public_packet(packet),
        "personas": personas,
        "analysts": {key: {"stance": engines[key]["stance"], "note": personas[key]["quote"], "cites": engines[key].get("cites") or []} for key in engines},
        "debate": debate,
        "consensus": {"p": pooled, "spread": spread, "verdict": decision["verdict"], "side": side, "stake": decision["stake"]},
        "risk": {"verdict": "allow" if engines["actuary"].get("clears") else "veto", "note": engines["actuary"].get("note"), "cites": engines["actuary"].get("cites") or []},
        "trader": (trader if trader and not trader.get("error") else None) or {"verdict": decision["verdict"], "side": side, "confidence": pooled, "note": f"consensus_p {pooled}", "cites": ["sim_p_side"]},
        "decision": decision,
        "fundamentals": fundamentals(packet, pooled),
        "source": "personas",
    }
    _explain_card(card)
    return card


def fundamentals(packet: dict, pooled: float | None) -> dict:
    """No-vig fair odds, hold, Kelly sizing and the pick-time line for CLV. Display only; stakes are set in _card."""
    try:
        from hub.war_learning import fair_american, hold, kelly_units, novig
        side = packet.get("chosen_side")
        over = side in ("over", "yes")
        op, up = packet.get("over_price"), packet.get("under_price")
        fair_side = novig(op, up) if over else novig(up, op)
        price = packet.get("chosen_price")
        cap = THIN_STAKE if packet.get("stat") == "anytime_td" and price is not None and int(price) >= 150 else MAX_STAKE
        return {
            "novig_side": None if fair_side is None else round(fair_side, 4),
            "fair_price": fair_american(fair_side),
            "hold": hold(op, up),
            "kelly_quarter_u": None if pooled is None or price is None else kelly_units(pooled, price, 0.25, cap),
            "stake_cap_u": cap,
            "pick_line": packet.get("line"),
            "pick_price": price,
            "pick_book": packet.get("book"),
        }
    except Exception as exc:
        return {"error": type(exc).__name__}


def _explain_card(card: dict) -> None:
    from hub.warroom_explain import consensus_why
    try:
        why = consensus_why(card)
    except Exception:
        why = "I lean this way on the meeting-ground number. Risk: one game is noisy. No locks."
    card["why"] = why
    if card.get("consensus") is not None:
        card["consensus"]["why"] = why


def run_prop(packet: dict, client, cache: dict, brain: dict | None = None) -> dict:
    from hub.warroom_brain import fresh
    from hub.warroom_engines import PERSONAS, PLAYBOOK, evaluate
    brain = brain or fresh()
    engines = evaluate(packet)
    voices = {}
    for key, engine in engines.items():
        voiced = _ask(
            client, cache,
            {**packet, "engine_p": engine["p"], "engine_lo": engine["lo"], "engine_hi": engine["hi"]},
            key,
            PERSONAS[key]["personality"] + " " + PLAYBOOK.get(key, "") + " Speak in first person, in that voice ('I picked this because...'). State your stance from engine_p. Use only numbers from the packet. Do not invent a number.",
            ANALYST_MODEL,
        )
        voices[key] = voiced
    debate = []
    posted = {f"{key}_p": engine["p"] for key, engine in engines.items()}
    # The squabble is a luxury. Skip it once 40% of the budget is gone.
    rich = not hasattr(client, "remaining") or client.remaining() > 0.6 * getattr(client, "budget", BUDGET_SECONDS)
    for key in (engines if rich else []):
        rebut = _ask(
            client, cache,
            {**packet, **posted},
            f"{key}-rebut",
            PERSONAS[key]["name"] + " rebuts the other personas using their p fields. Squabble, then move toward the numbers.",
            ANALYST_MODEL,
        )
        debate.append({"round": 2, "who": key, "quote": rebut.get("note"), "stance": rebut.get("stance")})
    from hub.warroom_brain import weights_for
    from hub.warroom_engines import log_odds_pool
    pooled, spread = log_odds_pool(engines, weights_for(brain, packet.get("stat") or ""))
    trader = _ask(
        client, cache,
        {**packet, "consensus_p": pooled, "spread": spread},
        "trader",
        "Head trader. Write the meeting-ground call. confidence must equal the consensus probability you are given.",
        DESK_MODEL,
        "trader",
    )
    card = _card(packet, engines, voices, brain, debate, trader)
    return card


def run_rules(packet: dict, brain: dict | None = None) -> dict:
    from hub.warroom_brain import fresh
    from hub.warroom_engines import evaluate
    brain = brain or fresh()
    engines = evaluate(packet)
    voices = {key: {"note": engine.get("note"), "stance": engine.get("stance")} for key, engine in engines.items()}
    return _card(packet, engines, voices, brain, [])


def _public_packet(packet: dict) -> dict:
    hidden = {"teammates_out"}
    return {key: value for key, value in packet.items() if key not in hidden or True}


def publish_warroom(root: Path | None = None, *, client=None, limit: int = MAX_PROPS) -> dict:
    root = root or ROOT
    data = root / "pwa" / "data"
    latest = json.loads((data / "latest.json").read_text())
    payload = json.loads((data / latest["file"]).read_text())
    out_path = data / "warroom.json"
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if client is None and not key:
        if out_path.exists():
            current = json.loads(out_path.read_text())
            if current.get("status") == "gemini":
                return {"status": "skipped", "kept": True, "path": str(out_path)}
        document = _rules_document(payload, limit, _brain_for(data), data)
        _attach_bot_parlays(document, payload, data)
        out_path.write_text(json.dumps(document, separators=(",", ":")))
        _write_log(data, document)
        _write_backtest(data)
        return {"status": "skipped", "path": str(out_path), "props": len(document["props"])}
    brain = _brain_for(data)
    # Write a valid engine-only card first, so a killed job still leaves fresh picks with reasons.
    try:
        early = _rules_document(payload, limit, brain, data)
        early["message"] = "Engine-only card. Gemini notes were still running."
        _attach_bot_parlays(early, payload, data)
        out_path.write_text(json.dumps(early, separators=(",", ":")))
    except Exception as exc:
        print(f"warroom early card failed: {type(exc).__name__}")
    if client is None:
        client = GeminiClient(key)
    cache = _load_cache(payload)
    cards = []
    budget_hit = False
    for packet in select_props(payload, limit):
        over = hasattr(client, "over_budget") and client.over_budget()
        budget_hit = budget_hit or over
        try:
            card = run_rules(packet, brain) if over else run_prop(packet, client, cache, brain)
        except Exception as exc:
            print(f"warroom prop {packet.get('id')} fell back: {type(exc).__name__}")
            try:
                card = run_rules(packet, brain)
            except Exception:
                continue
        cards.append(card)
    cap_game_exposure(cards)
    _name_botn(cards)
    spoke = bool(getattr(client, "used", {}))
    status = "gemini" if spoke else "rules"
    document = _document(payload, cards, status=status, calls=getattr(client, "calls", None))
    _attach_parlays(document, payload, brain, client, cache, data)
    _polish_headlines(document, client, cache)
    try:
        _save_cache(payload, cache)
    except OSError:
        pass
    _attach_bot_parlays(document, payload, data)
    document["models_used"] = getattr(client, "used", {})
    document["budget"] = {"seconds": getattr(client, "budget", None), "hit": budget_hit or (hasattr(client, "over_budget") and client.over_budget()),
                          "elapsed": None if not hasattr(client, "started") else round(time.monotonic() - client.started, 1)}
    if not spoke:
        document["message"] = "Gemini did not answer in time, so the engines voted alone. Every pick still shows its reasons."
    out_path.write_text(json.dumps(document, separators=(",", ":")))
    _write_log(data, document)
    _write_backtest(data)
    return {"status": status, "path": str(out_path), "props": len(cards), "calls": getattr(client, "calls", None), "budget": document["budget"]}


def _polish_headlines(document: dict, client, cache) -> None:
    """Gemini may smooth the two headline whys. Never required, never trusted with numbers."""
    try:
        night = document.get("bet_of_the_night")
        if night and night.get("why"):
            night["why"] = polish(client, cache, night["why"], "botn|" + str(night.get("id")))
            for card in document.get("props") or []:
                if card["packet"]["id"] == night.get("id"):
                    card["why"] = night["why"]
                    card.setdefault("consensus", {})["why"] = night["why"]
        desk = document.get("parlays") or {}
        ticket = desk.get("parlay_of_the_night")
        if ticket and ticket.get("why"):
            ticket["why"] = polish(client, cache, ticket["why"], "potn|" + "|".join(leg.get("id", "") for leg in ticket.get("legs") or []))
    except Exception as exc:
        print(f"warroom polish skipped: {type(exc).__name__}")


def _rules_document(payload: dict, limit: int, brain: dict | None = None, data: Path | None = None) -> dict:
    cards = []
    for packet in select_props(payload, limit):
        try:
            cards.append(run_rules(packet, brain))
        except Exception as exc:
            print(f"warroom rules prop {packet.get('id')} skipped: {type(exc).__name__}")
    cap_game_exposure(cards)
    _name_botn(cards)
    document = _document(payload, cards, status="skipped", calls=0)
    if data is not None and brain is not None:
        _attach_parlays(document, payload, brain, None, None, data)
    return document


def _weak_bet(decision: dict) -> bool:
    """True when a BET is a thin fallback, has fewer than two bots, or sits under the 53% bar."""
    if decision.get("thin"):
        return True
    agree = decision.get("agree")
    if isinstance(agree, (int, float)) and agree < 2:
        return True
    blended = decision.get("blended_p")
    if isinstance(blended, (int, float)) and blended < MIN_POOLED:
        return True
    return False


def _cap_thin_stakes(cards: list[dict]) -> None:
    """Thin or weakly backed BETs never get more than 0.03u. The why uses this stake."""
    for card in cards:
        decision = card.get("decision") or {}
        if decision.get("verdict") != "BET" or not _weak_bet(decision):
            continue
        stake = float(decision.get("stake") or 0)
        if stake <= THIN_STAKE:
            continue
        decision["stake"] = THIN_STAKE
        if card.get("consensus") is not None:
            card["consensus"]["stake"] = THIN_STAKE
        _explain_card(card)


def _is_qb_atd(card: dict) -> bool:
    pkt = card.get("packet") or {}
    return pkt.get("stat") == "anytime_td" and (pkt.get("pos") or "").upper() == "QB"


def _is_under(card: dict) -> bool:
    dec = card.get("decision") or {}
    pkt = card.get("packet") or {}
    side = str(dec.get("side") or pkt.get("chosen_side") or "").lower()
    return side == "under"


def _botn_rank_key(card: dict) -> tuple:
    """Overs first (Nick, 12/18): a positive-EV over beats any under.

    Order: positive-EV non-QB-TD over/yes, positive-EV QB-TD yes, then non-thin, then EV.
    Unders only win Bet of the Night when no positive-EV over exists.
    """
    dec = card.get("decision") or {}
    ev = dec.get("ev")
    ev = -9.0 if ev is None else float(ev)
    pos = ev > 0.0
    over = not _is_under(card)
    not_thin = not bool(dec.get("thin"))
    not_qb_atd = not _is_qb_atd(card)
    return (over and pos and not_qb_atd, over and pos, not_thin, ev)


def _name_botn(cards: list[dict]) -> None:
    """Always name one play. If nothing clears the Actuary, take the best at 0.03u and flag it thin."""
    live = [card for card in cards if card["decision"]["verdict"] == "BET"]
    if not live and cards:
        pos_overs = [c for c in cards if not _is_under(c) and (c["decision"].get("ev") or -9) > 0]
        pool = [c for c in pos_overs if not _is_qb_atd(c)] or pos_overs or [c for c in cards if not _is_qb_atd(c) and (c["decision"].get("ev") or -9) > 0] or cards
        night = max(pool, key=lambda card: card["decision"].get("ev") or -9)
        night["decision"]["verdict"] = "BET"
        night["decision"]["stake"] = THIN_STAKE
        night["decision"]["thin"] = True
        night["decision"]["why"] = "thin"
        if night.get("consensus"):
            night["consensus"]["verdict"] = "BET"
            night["consensus"]["stake"] = THIN_STAKE
        _explain_card(night)
    _cap_thin_stakes(cards)


def _document(payload: dict, cards: list[dict], *, status: str, calls) -> dict:
    bets = [card for card in cards if card["decision"]["verdict"] == "BET"]
    night = max(bets, key=_botn_rank_key) if bets else None
    # Overs first (Nick, 12/18): if the named play is an under or a QB anytime-TD long shot and a
    # positive-EV non-QB-TD over exists on the card, name that over instead (thin, 0.03u).
    if night is not None and (_is_under(night) or _is_qb_atd(night)):
        overs = [c for c in cards if not _is_under(c) and not _is_qb_atd(c) and float(c["decision"].get("ev") or -9) > 0]
        if overs:
            night = max(overs, key=_botn_rank_key)
            if night["decision"].get("verdict") != "BET":
                night["decision"]["verdict"] = "BET"
                night["decision"]["stake"] = THIN_STAKE
                night["decision"]["thin"] = True
                night["decision"]["why"] = "thin"
                if night.get("consensus"):
                    night["consensus"]["verdict"] = "BET"
                    night["consensus"]["stake"] = THIN_STAKE
                _explain_card(night)
    document = {
        "season": payload.get("season"),
        "week": payload.get("week"),
        "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": status,
        "message": "War Room runs on the next scheduled GitHub job" if status != "gemini" else "Gemini notes are on the card. They cite only fields from the prop packet.",
        "models": {"analysts": ANALYST_MODEL, "desk": DESK_MODEL},
        "calls": calls,
        "props_sent": len(cards),
        "bet_of_the_night": None if night is None else {"id": night["packet"]["id"], "player": night["packet"].get("player"), "stake": night["decision"]["stake"], "side": night["decision"]["side"], "thin": bool(night["decision"].get("thin")), "why": night.get("why")},
        "props": cards,
        "picks_of_week": _picks_of_week(cards, payload),
        "backtest": _backtest_block(),
    }
    try:
        from hub.referees import attach_warroom
        attach_warroom(document)
    except Exception as exc:
        print(f"warroom refs skipped: {type(exc).__name__}")
    return document


def _picks_of_week(cards: list[dict], payload: dict | None = None) -> dict:
    """Each persona's own Pick of the Week. A failure here never breaks the card."""
    try:
        from hub.warroom_explain import picks_of_week
        out = picks_of_week(cards)
    except Exception as exc:
        print(f"warroom picks of the week skipped: {type(exc).__name__}")
        out = {}
    if payload:
        try:
            note_pick = _nick_notes_board_pick(payload)
            if note_pick:
                out["nick_notes"] = note_pick
            else:
                # No notes-backed play on the board: Nick's Notes skips the week, no untagged fallback.
                out.pop("nick_notes", None)
        except Exception as exc:
            print(f"nick notes pick of the week skipped: {type(exc).__name__}")
    return out


def _nick_notes_board_pick(payload: dict) -> dict | None:
    """Scan every live board prop, not just the 12 meeting-ground cards, for Nick's pick."""
    from hub.nick_notes import pick_from_packets
    from hub.warroom_engines import PERSONAS
    from hub.warroom_explain import pick_label
    games = {game["id"]: game for game in payload.get("games") or []}
    packets = []
    for player in payload.get("players") or []:
        if blocked(player):
            continue
        game = games.get(player.get("game")) or {}
        if game.get("completed"):
            continue
        for stat, block in (player.get("stats") or {}).items():
            if block.get("line") is None and stat != "anytime_td":
                continue
            if block.get("over") is None and block.get("under") is None:
                continue
            if block.get("line_source") not in {None, "live"} and not block.get("board"):
                continue
            try:
                packet = build_packet(player, stat, block, game, _alpha_form(payload, player.get("name"), stat))
            except Exception:
                continue
            packet["week"] = payload.get("week")
            packets.append(packet)
    picked = pick_from_packets(packets)
    if not picked:
        return None
    packet, engine, side, price = picked["packet"], picked["engine"], picked["side"], picked["price"]
    why = engine.get("reason") or engine.get("note") or ""
    if engine.get("small_stake"):
        why = why + " Small stake only."
    if engine.get("under_rule") and side == "under":
        if "under" not in why.lower():
            why = why + " That's an under."
    return {
        "persona": "nick_notes",
        "name": PERSONAS["nick_notes"]["name"],
        "motto": PERSONAS["nick_notes"].get("motto"),
        "id": packet.get("id"),
        "player": packet.get("player"),
        "team": packet.get("team"),
        "game": packet.get("game"),
        "stat": packet.get("stat"),
        "line": packet.get("line"),
        "side": side,
        "price": price,
        "book": packet.get("book"),
        "sim_mean": packet.get("sim_mean"),
        "sim_p": packet.get("sim_p_side"),
        "novig": packet.get("novig"),
        "p": engine.get("p_over") if side in {"over", "yes"} else (None if engine.get("p_over") is None else round(1 - engine["p_over"], 4)),
        "ev": engine.get("edge_lo"),
        "stance": side,
        "forced": False,
        "stake_cap": 0.03 if engine.get("small_stake") else None,
        "why": why or f"I take {pick_label(packet, side)}.",
    }


def _review_rows() -> list[dict]:
    path = PWA_DATA / "week-2026-09-review.json"
    if not path.exists():
        return []
    return json.loads(path.read_text()).get("rows") or []


def _attach_parlays(document: dict, payload: dict, brain: dict, client, cache, data: Path) -> None:
    from hub.parlay import build_desk
    try:
        desk = build_desk(payload, brain, client=client, cache=cache, draws_path=data / "parlay-draws.json")
    except Exception as exc:
        print(f"warroom parlay desk failed: {type(exc).__name__}")
        document["parlays"] = {"error": type(exc).__name__, "parlay_of_the_night": None, "alternates": []}
        return
    document["parlays"] = desk
    if client is not None:
        document["calls"] = getattr(client, "calls", document.get("calls"))


def _attach_bot_parlays(document: dict, payload: dict, data: Path) -> None:
    try:
        from hub.bot_parlays import attach
        attach(document, payload, data)
    except Exception as exc:
        print(f"bot parlays skipped: {type(exc).__name__}")


def _backtest_block(data: Path | None = None) -> dict:
    """Walk-forward held-out backtest over every graded week (war_learning). Falls back to the old Week 9 check."""
    try:
        from hub.war_learning import build_report
        report = build_report(data or PWA_DATA)
        if report.get("ready"):
            return {k: report[k] for k in ("season", "week", "held_out", "method", "plain_sim", "old_war_room", "war_room",
                                           "beats_plain_sim", "trusted", "weights", "note")}
    except Exception as exc:
        print(f"walk-forward backtest skipped: {type(exc).__name__}: {str(exc)[:200]}")
    return backtest_rules(_review_rows())


def _write_backtest(data: Path) -> None:
    try:
        from hub.war_learning import refresh
        result = refresh(data)
        if result.get("refreshed"):
            print(json.dumps({"war_learning": result}, default=str)[:800])
            return
    except Exception as exc:
        print(f"war learning refresh skipped: {type(exc).__name__}: {str(exc)[:200]}")
    report = backtest_rules(_review_rows())
    cached = data / "parlay-backtest.json"
    if cached.exists():
        try:
            report["parlays"] = json.loads(cached.read_text())
        except json.JSONDecodeError:
            report["parlays"] = None
    (data / "warroom-backtest.json").write_text(json.dumps(report, indent=2))


def _write_log(data: Path, document: dict) -> None:
    path = data / "warroom-log.json"
    current = {"weeks": []}
    if path.exists():
        try:
            current = json.loads(path.read_text())
        except json.JSONDecodeError:
            current = {"weeks": []}
    weeks = [row for row in current.get("weeks") or [] if not (row.get("season") == document.get("season") and row.get("week") == document.get("week"))]
    weeks.append({
        "season": document.get("season"),
        "week": document.get("week"),
        "status": document.get("status"),
        "verdicts": [
            {
                "id": card["packet"]["id"],
                "player": card["packet"].get("player"),
                "stat": card["packet"].get("stat"),
                "game": card["packet"].get("game"),
                "verdict": card["decision"]["verdict"],
                "side": card["decision"].get("side"),
                "line": card["packet"].get("line"),
                "price": card["decision"].get("price"),
                "stake": card["decision"].get("stake"),
                "ev": card["decision"].get("ev"),
                "agree": card["decision"].get("agree"),
            }
            for card in document.get("props") or []
        ],
    })
    path.write_text(json.dumps({"weeks": weeks}, separators=(",", ":")))


def _cache_path(payload: dict) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{payload.get('season')}-{payload.get('week')}.json"


def _load_cache(payload: dict) -> dict:
    path = _cache_path(payload)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}


def _save_cache(payload: dict, cache: dict) -> None:
    _cache_path(payload).write_text(json.dumps(cache))
