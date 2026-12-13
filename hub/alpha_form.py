"""Big Buck Hunter (internal key "alpha"): last-3 form, opponent defense, and the alt-line hunt.

Pure functions, no I/O. The projection leans on the last 3 games (0.6 L3 / 0.4 season), is nudged by the
opponent's defense against the position (capped +-20%), and anchored lightly to the sim. Hit chances come from a
normal (yards) or negative-binomial (counts) spread around the projection. Spreads are calibrated on the W9-13 backtest.

An alt LADDER with listed prices is not on the free feed (Action Network publishes main lines only), so the hunt
returns a target rung with the model's hit chance, the breakeven price and the price Nick needs for a +5% edge.
It never invents a price. When a packet carries a real ladder (packet["alt_ladder"]) it takes the highest rung
that is still +EV at the listed price.
"""

from __future__ import annotations

import math

W_L3 = 0.6            # weight on the last 3 games (season gets the rest)
SIM_ANCHOR = 0.35     # share of the final projection that stays on the sim (it knows injuries, roles, weather). W12-13 backtest: pure last-3 form was worse than the sim, so he is anchored
DEF_CAP = 0.20        # opponent-defense factor is clamped to 1 +- 20%
MODEL_WEIGHT = 0.6    # how far Alpha moves from the no-vig price toward his own number (the rest stays with the market)
GUTSY_EDGE = 0.14     # max probability points Alpha may sit away from the no-vig market (other bots use 0.10)
ALT_HAIRCUT = 0.80    # W12-13 backtest: alt targets the model gave 56% hit 42%, so alt hit chances are cut by 20%
MIN_ALT_P = 0.35      # an alt rung must still hit at least this often after the haircut
NEED_EDGE = 0.05      # price Nick needs on an alt target for +5% EV

# kind: yards -> normal with sd = max(floor, cv * mean); count -> negative binomial (var = mu + mu^2 / k)
SPEC = {
    "pass_yds": {"kind": "yards", "cv": 0.34, "floor": 50.0, "step": 25, "min_rung": 175},
    "rush_yds": {"kind": "yards", "cv": 0.88, "floor": 16.0, "step": 10, "min_rung": 30},
    "rec_yds": {"kind": "yards", "cv": 0.82, "floor": 16.0, "step": 10, "min_rung": 30},
    "rush_rec_yds": {"kind": "yards", "cv": 0.62, "floor": 20.0, "step": 10, "min_rung": 40},
    "receptions": {"kind": "count", "k": 5.0, "step": 1, "min_rung": 3},
    "completions": {"kind": "count", "k": 25.0, "step": 2, "min_rung": 14},
    "rush_att": {"kind": "count", "k": 14.0, "step": 2, "min_rung": 8},
}
LIMITED = {"questionable", "doubtful", "limited", "probable", "out"}


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _nb_cdf(k: int, mu: float, disp: float) -> float:
    """P(X <= k) for a negative binomial with mean mu and size disp."""
    if k < 0:
        return 0.0
    mu = max(mu, 1e-6)
    p = disp / (disp + mu)
    total = 0.0
    for i in range(0, k + 1):
        total += math.exp(math.lgamma(i + disp) - math.lgamma(disp) - math.lgamma(i + 1) + disp * math.log(p) + i * math.log(1.0 - p))
    return min(1.0, total)


def p_at_least(stat: str, mean: float, rung: float) -> float | None:
    """P(stat >= rung), where rung is a whole number ('90+ yards'). Main lines x.5 use p_over()."""
    spec = SPEC.get(stat)
    if spec is None or mean is None or mean <= 0:
        return None
    if spec["kind"] == "yards":
        sd = max(spec["floor"], spec["cv"] * mean)
        return 1.0 - _phi((rung - 0.5 - mean) / sd)
    return 1.0 - _nb_cdf(int(math.ceil(rung)) - 1, mean, spec["k"])


def p_over(stat: str, mean: float, line: float) -> float | None:
    """P(over a x.5 line). A whole-number line is a push-able line: use the half above."""
    return p_at_least(stat, mean, math.floor(line) + 1)


GROUP_STATS = {"RB_RUSH": {"rush_yds", "rush_att"}, "WR_REC": {"rec_yds", "receptions"}, "TE_REC": {"rec_yds", "receptions"},
               "QB_PASS": {"pass_yds", "completions"}}


def defense_factor(dvp: dict | None, stat: str | None = None) -> tuple[float, str | None]:
    """(factor, label). dvp mult is the hub's defense-vs-position multiplier; rank 1 = allows the most."""
    if not isinstance(dvp, dict) or dvp.get("mult") is None:
        return 1.0, None
    group_key = str(dvp.get("group") or "")
    if stat is not None and group_key in GROUP_STATS and stat not in GROUP_STATS[group_key]:
        return 1.0, None  # the grade is for a different job (an RB's rush grade says nothing about his catches)
    try:
        mult = float(dvp["mult"])
    except (TypeError, ValueError):
        return 1.0, None
    factor = max(1.0 - DEF_CAP, min(1.0 + DEF_CAP, mult))
    rank = dvp.get("rank")
    group = str(dvp.get("group") or "").replace("_", " ").lower()
    opp = dvp.get("opp") or "opp"
    if isinstance(rank, int):
        tone = "soft" if rank <= 10 else "tough" if rank >= 23 else "average"
        return factor, f"{opp} D is {tone} vs {group} (allows #{rank} of 32)"
    return factor, f"{opp} D vs {group} x{factor:.2f}"


def project(form: dict | None, sim_mean: float | None, dvp: dict | None = None, injury: str | None = None, stat: str | None = None) -> dict | None:
    """Projection for one player-stat. form = {"l3": avg, "season": avg, "games": n}. None without form."""
    if not form or form.get("l3") is None or form.get("season") is None:
        return None
    l3, season, games = float(form["l3"]), float(form["season"]), int(form.get("games") or 0)
    w = W_L3
    if games < 3:
        w *= games / 3.0
    limited = str(injury or "").strip().lower() in LIMITED
    if limited:
        w *= 0.5   # a hurt or limited player: his recent games say less about this one
    base = w * l3 + (1.0 - w) * season
    factor, label = defense_factor(dvp, stat)
    form_part = base * factor
    proj = form_part if sim_mean is None else (1.0 - SIM_ANCHOR) * form_part + SIM_ANCHOR * float(sim_mean)
    return {"proj": round(proj, 2), "l3": round(l3, 2), "season": round(season, 2), "games": games, "w_l3": round(w, 3),
            "def_factor": round(factor, 3), "def_label": label, "limited": limited}


def american_from_p(p: float) -> int | None:
    """Breakeven American price for win probability p."""
    if p is None or p <= 0 or p >= 1:
        return None
    return int(round(-100.0 * p / (1.0 - p))) if p >= 0.5 else int(round(100.0 * (1.0 - p) / p))


def ev(p: float, price: int) -> float:
    dec = price / 100.0 if price > 0 else 100.0 / -price
    return p * dec - (1.0 - p)


def _ladder(stat: str, line: float, proj: float, side: str) -> list[int]:
    spec = SPEC[stat]
    step = spec["step"]
    top = int(proj * 1.6) + 2 * step
    rungs = list(range(spec["min_rung"], top + 1, step))
    if side == "over":
        return [r for r in rungs if r > math.floor(line) + 0 and r - 0.5 > line]
    return [r for r in rungs if r - 0.5 < line]


def hunt(stat: str, line: float, proj: float, side: str, ladder: list[dict] | None = None) -> dict | None:
    """Pick Alpha's alt rung. side 'over' or 'under'. Returns None when the main line is the better play.

    ladder = real listed alts [{"line": 89.5, "over": 140, "under": -190, "book": "DK"}]. With it the pick is the most
    aggressive rung that is +EV at the listed price. Without it the pick is the target rung with breakeven/need prices.
    """
    spec = SPEC.get(stat)
    if spec is None or proj is None:
        return None
    step = spec["step"]
    if side == "over":
        if proj < line + max(step, 0.15 * line):
            return None
    elif proj > line - max(step, 0.15 * line):
        return None
    if ladder:
        best = None
        for row in sorted(ladder, key=lambda r: float(r["line"]), reverse=(side == "under")):
            price = row.get(side)
            alt_line = float(row["line"])
            if price is None or (side == "over" and alt_line <= line) or (side == "under" and alt_line >= line):
                continue
            p_over_alt = p_over(stat, proj, alt_line)
            if p_over_alt is None:
                continue
            p = (p_over_alt if side == "over" else 1.0 - p_over_alt) * ALT_HAIRCUT
            if p >= MIN_ALT_P and ev(p, int(price)) > 0:
                if best is None or (side == "over" and alt_line > best["line"]) or (side == "under" and alt_line < best["line"]):
                    best = {"line": alt_line, "side": side, "price": int(price), "book": row.get("book"), "p": round(p, 4),
                            "ev": round(ev(p, int(price)), 4), "listed": True}
        return best
    rungs = _ladder(stat, line, proj, side)
    pick = None
    if side == "over":
        for r in rungs:
            p = p_at_least(stat, proj, r)
            p = None if p is None else p * ALT_HAIRCUT
            if r <= proj and p is not None and p >= MIN_ALT_P:
                pick = (r, p)
        if pick:
            r, p = pick
            alt_line = r - 0.5
        else:
            return None
    else:
        for r in sorted(rungs, reverse=True):
            p_over_r = p_over(stat, proj, r - 0.5)
            p = None if p_over_r is None else (1.0 - p_over_r) * ALT_HAIRCUT
            if r >= proj and p is not None and p >= MIN_ALT_P:
                pick = (r, p)
        if pick:
            r, p = pick
            alt_line = r - 0.5
        else:
            return None
    need = None
    dec_needed = (1.0 + NEED_EDGE) / p
    need = int(round((dec_needed - 1.0) * 100)) if dec_needed >= 2.0 else int(round(-100.0 / (dec_needed - 1.0)))
    return {"line": alt_line, "side": side, "price": None, "book": None, "p": round(p, 4), "ev": None, "listed": False,
            "breakeven": american_from_p(p), "need_price": need}
