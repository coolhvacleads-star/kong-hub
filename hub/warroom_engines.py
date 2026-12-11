"""Deterministic engines for the War Room personas.

The model may only talk about these numbers. A short opponent sample shrinks
the probability toward a coin flip. It does not veto the prop.
"""

from __future__ import annotations

import math

from hub.odds import ev_per_unit

PERSONAS = {
    "professor": {
        "name": "The Professor",
        "personality": "Stat genius and a bit of a lecturer. Talks in distributions, sample sizes and calibrated probabilities. Shrinks small samples, never trusts a hot streak, and corrects anyone who rounds badly.",
        "motto": "The distribution doesn't care how you feel.",
    },
    "alpha": {
        "name": "Alpha",
        "personality": "Arrogant market winner. Thinks the books are slow and loves taking their lunch money. Talks about price, closing line and EV like trophies, but still only bets numbers that are real.",
        "motto": "The price is the trophy.",
    },
    "actuary": {
        "name": "The Actuary",
        "personality": "Risk-averse sizing nerd. Worries out loud, lives on the low end of the band, quotes quarter-Kelly and blocks any bet whose worst case is a loser.",
        "motto": "Survive first, then compound.",
    },
    "coordinator": {
        "name": "The Coordinator",
        "personality": "NFL nuance genius who lives in the film room. Talks trenches, game script, weather, target share and who is actually on the field after the injury report.",
        "motto": "Football is played on the field, not the spreadsheet.",
    },
    "nick_notes": {
        "name": "Nick's Notes",
        "personality": "Picks only from Nick's own scouting notes and team grades. Trusted players and weak opposing defenses first. Prefers alt overs. Speaks in short, confident notes, never invents a number the notes don't support, and never promises a lock.",
        "motto": "If I didn't write it down, I don't bet it.",
    },
}

# Meeting-ground voters. nick_notes is graded and shown, but does not vote in the pool.
CONSENSUS_KEYS = ("professor", "alpha", "actuary", "coordinator")


def _clamp(value: float, lo: float = 0.01, hi: float = 0.99) -> float:
    return max(lo, min(hi, value))


BASE_SAMPLE = 12.0


def _evidence(games) -> float:
    """The sim is built on the player's full recent sample, not just games vs this opponent.

    No history vs the opponent is neutral (the sim already applies a 1.0 multiplier),
    so it never zeroes the edge. Each meeting adds a little extra confidence.
    """
    extra = 0.0 if games is None else max(0.0, min(8.0, float(games)))
    return BASE_SAMPLE + extra


MAX_MARKET_EDGE = 0.10  # 10 probability points vs the no-vig market, after shrink


def shrink(prob: float | None, games, k: float, prior: float = 0.5) -> float | None:
    """Weight the evidence by n/(n+k). The prior is the price, not a coin flip, on a longshot."""
    if prob is None:
        return None
    n = _evidence(games)
    return (n * float(prob) + k * float(prior)) / (n + k)


def toward_market(prob: float | None, prior: float, cap: float = MAX_MARKET_EDGE) -> float | None:
    """Do not let a calibrated probability claim more than `cap` versus the market."""
    if prob is None:
        return None
    p = float(prob)
    m = float(prior)
    return m + max(-cap, min(cap, p - m))


def calibrated(prob: float | None, games, k: float, prior: float = 0.5, cap: float = MAX_MARKET_EDGE) -> float | None:
    """Shrink toward the no-vig price, then cap the remaining edge."""
    return toward_market(shrink(prob, games, k, prior), prior, cap)


def _band(prob: float, games, k: float) -> tuple[float, float]:
    """A short sample widens the band. The band is not lifted up to a coin flip."""
    n = _evidence(games)
    width = 0.06 * k / (n + k)
    return round(max(0.005, prob - width), 4), round(min(0.995, prob + width), 4)


def _stance(prob: float, side: str) -> str:
    if prob >= 0.53:
        return side
    if prob <= 0.47 and side in {"over", "yes"}:
        return "under" if side == "over" else "pass"
    if prob <= 0.47 and side == "under":
        return "over"
    return "pass"


def _prior(packet: dict) -> float:
    novig = packet.get("novig")
    if isinstance(novig, (int, float)):
        return float(novig)
    return 0.5


def _role_doubt(packet: dict) -> float:
    """Extra shrink when the sim moved his volume for a teammate's absence on thin history."""
    vac = packet.get("vacuum")
    if not isinstance(vac, dict):
        return 0.0
    move = max(abs(float(vac.get("tgt") or 0.0)), abs(float(vac.get("car") or 0.0)) / 2.0)
    n = int(vac.get("n") or 0)
    if move < 0.75:
        return 0.0
    return 6.0 if n < 2 else 3.0 if n < 4 else 0.0


def professor(packet: dict) -> dict:
    sim = packet.get("sim_p_side")
    games = packet.get("vs_opp_games")
    prior = _prior(packet)
    k = 6 + _role_doubt(packet)
    p = calibrated(sim, games, k, prior)
    if p is None:
        p = 0.5
    lo, hi = _band(p, games, k)
    side = packet.get("chosen_side") or "over"
    vac = packet.get("vacuum") or {}
    note = f"sim_p_side {sim} shrunk with vs_opp_games {games}"
    if k > 6:
        note += f"; his role changed with teammates out ({vac.get('tgt', vac.get('car'))} per game) on only {vac.get('n', 0)} games of history, so I shrink harder"
    return {
        "p": round(p, 4),
        "lo": lo,
        "hi": hi,
        "stance": _stance(p, side),
        "note": note,
        "cites": ["sim_p_side", "vs_opp_games"] + (["vacuum", "vacuum_n"] if k > 6 else []),
    }


def alpha(packet: dict) -> dict:
    sim = packet.get("sim_p_side")
    novig = packet.get("novig")
    ev = packet.get("ev")
    games = packet.get("vs_opp_games")
    prior = _prior(packet)
    if sim is None:
        p = prior
    elif ev is not None and ev > 0:
        # Still more aggressive than the Professor, but cannot print a 20-point raw edge.
        p = calibrated(float(sim), games, 4, prior)
    else:
        p = float(novig if novig is not None else sim)
        p = toward_market(p, prior)
    move = packet.get("line_move") if isinstance(packet.get("line_move"), dict) else None
    steam = 0.0
    if move and isinstance(move.get("toward_steps"), (int, float)):
        # Market moving toward (or away from) our side since our first capture. Small, capped, graded by CLV.
        steam = max(-0.015, min(0.015, 0.005 * float(move["toward_steps"])))
        p = toward_market(_clamp(p + steam), prior)
    lo, hi = _band(p, games, 4)
    side = packet.get("chosen_side") or "over"
    note = f"ev {ev} novig {novig} sim_p_side {sim}"
    if move:
        note += f"; market moved {'with' if steam > 0 else 'against' if steam < 0 else 'flat on'} us since first capture ({move.get('from', move.get('from_price'))} -> {move.get('to', move.get('to_price'))})"
    if packet.get("best_price") is not None and packet.get("best_price") != packet.get("chosen_price"):
        note += f"; best price {packet.get('best_book')} {packet.get('best_price')}"
    return {
        "p": round(p, 4),
        "lo": lo,
        "hi": hi,
        "steam": round(steam, 4),
        "stance": _stance(p, side),
        "note": note,
        "cites": ["ev", "novig", "sim_p_side"] + (["line_move"] if move else []) + (["best_price"] if packet.get("best_price") is not None else []),
    }


def actuary(packet: dict, professor_p: float) -> dict:
    games = packet.get("vs_opp_games")
    prior = _prior(packet)
    k = 12 + _role_doubt(packet)
    p = calibrated(professor_p, games, k, prior)
    if p is None:
        p = 0.5
    lo, hi = _band(p, games, k)
    price = packet.get("chosen_price")
    edge_lo = None if price is None else round(ev_per_unit(lo, int(price)), 4)
    side = packet.get("chosen_side") or "over"
    return {
        "p": round(p, 4),
        "lo": lo,
        "hi": hi,
        "edge_lo": edge_lo,
        "clears": edge_lo is None or edge_lo >= 0,
        "stance": _stance(p, side),
        "note": f"edge_lo {edge_lo} vs_opp_games {games}" + ("; role-change uncertainty widens my band" if k > 12 else ""),
        "cites": ["vs_opp_games", "chosen_price"] + (["vacuum_n"] if k > 12 else []),
    }


def _film_note(packet: dict) -> str:
    """Who is out, who the sim gave the work to, and the script. Explains the sim; does not move p twice."""
    bits = []
    out = packet.get("team_out_volume") or []
    if out:
        names = ", ".join(f"{o.get('name')} ({o.get('tgt_pg')} tgt, {o.get('rush_pg')} car/g)" for o in out[:3])
        games = packet.get("games_without") or []
        bits.append(f"out: {names}; {len(games)} past game{'' if len(games) == 1 else 's'} without {'them' if len(out) > 1 else 'him'}")
    vac = packet.get("vacuum") or {}
    if vac.get("tgt") or vac.get("car"):
        bits.append(f"his share moved {vac.get('tgt', 0):+} tgt / {vac.get('car', 0):+} car per game" + (" (depth fill)" if vac.get("depth_fill") else ""))
    if packet.get("qb1_out"):
        bits.append("QB1 out, backup under center")
    ts = packet.get("team_spread")
    if isinstance(ts, (int, float)) and abs(ts) >= 6.5:
        bits.append(f"script: {'big favorite, run-heavy late' if ts < 0 else 'big underdog, pass-heavy late'} ({ts:+})")
    return ("; " + "; ".join(bits)) if bits else ""


def coordinator(packet: dict) -> dict:
    sim = packet.get("sim_p_side")
    base = 0.5 if sim is None else float(sim)
    delta = 0.0
    ol = packet.get("ol_edge")
    if isinstance(ol, (int, float)):
        delta += max(-0.04, min(0.04, float(ol) / 250.0))
    wind = packet.get("wind_mph")
    roof = str(packet.get("roof") or "")
    stat = str(packet.get("stat") or "")
    if isinstance(wind, (int, float)) and wind >= 15 and roof not in {"indoor", "dome", "canopy", "closed", "retractable"} and stat.startswith("pass"):
        delta -= 0.02
    if packet.get("injury_status") in {"Q", "QUESTIONABLE"}:
        delta -= 0.02
    p = toward_market(_clamp(base + delta), _prior(packet))
    lo, hi = _band(p, packet.get("vs_opp_games"), 8)
    side = packet.get("chosen_side") or "over"
    return {
        "p": round(p, 4),
        "lo": lo,
        "hi": hi,
        "delta": round(delta, 4),
        "stance": _stance(p, side),
        "note": f"ol_edge {ol} wind_mph {wind} injury_status {packet.get('injury_status')}" + _film_note(packet),
        "cites": ["ol_edge", "wind_mph", "injury_status", "sim_p_side"] + (["vacuum", "team_out_volume"] if packet.get("team_out_volume") else []) + (["team_spread"] if packet.get("team_spread") is not None else []),
    }


def nick_notes(packet: dict) -> dict:
    from hub.nick_notes import score_packet
    out = score_packet(packet)
    # Nick's Notes plays overs and anytime yes only. Enforced here as well as in score_packet.
    if out.get("stance") not in {"over", "yes", "pass"}:
        out = dict(out, stance="pass", under_rule=False)
    return out


def evaluate(packet: dict) -> dict[str, dict]:
    prof = professor(packet)
    return {
        "professor": prof,
        "alpha": alpha(packet),
        "actuary": actuary(packet, prof["p"]),
        "coordinator": coordinator(packet),
        "nick_notes": nick_notes(packet),
    }


def log_odds_pool(engines: dict[str, dict], weights: dict[str, float]) -> tuple[float, float]:
    """Weighted meeting ground. Returns (probability, disagreement spread)."""
    total = 0.0
    acc = 0.0
    probs = []
    for key, engine in engines.items():
        if key not in CONSENSUS_KEYS:
            continue
        weight = max(0.1, float(weights.get(key, 0.25)))
        p = _clamp(float(engine["p"]))
        probs.append(p)
        acc += weight * math.log(p / (1.0 - p))
        total += weight
    pooled = 1.0 / (1.0 + math.exp(-acc / total))
    return round(_clamp(pooled), 4), round(max(probs) - min(probs), 4)
