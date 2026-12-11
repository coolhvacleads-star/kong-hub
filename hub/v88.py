"""v88 calibration constants from the 2026 Week 9-13 backtest.

Keep in sync with the V88 block at the top of pwa/sim-engine.js.
  qb_att_delta, qb_ypa_mult  starter QB attempts down, yards per attempt up (yards re-solved to bias ~0)
  te_target, rb_target       catch-share trim on TE and RB (WR absorbs the rest through the team target budget)
  te_ypr, rb_ypr             yards-per-catch trim on TE and RB (the sim ran TE yards about 17 percent high)
  td_a, td_cap               raw anytime TD lift by position, applied before the book-price cap
  max_w, p_cap               market blend ceiling per stat (sim weight vs the no-vig price) and the probability cap
"""

V88 = {
    "qb_att_delta": 1.5,
    "qb_ypa_mult": 1.035,
    "te_target": 0.94,
    "rb_target": 0.96,
    "te_ypr": 0.92,
    "rb_ypr": 0.95,
    "td_a": {"QB": 0.9, "RB": 0.15, "WR": 0.8, "TE": 0.6},
    "td_cap": 0.9,
    "max_w": {"pass_yds": 0.30, "completions": 0.50, "pass_td": 0.60, "rush_yds": 0.15, "receptions": 0.20,
              "rec_yds": 0.30, "rush_rec_yds": 0.20, "rush_att": 0.40, "pass_att": 0.40},
    "p_cap": 0.62,
}


def v88_td(prob: float, pos) -> float:
    """Lift a raw anytime probability toward the observed 2026 hit rate: p * (1 + a * (1 - p))."""
    a = float(V88["td_a"].get(str(pos or ""), 0.5))
    p = max(0.0, float(prob))
    return min(float(V88["td_cap"]), p * (1.0 + a * (1.0 - p)))


def cap_side(p: float) -> float:
    """No side of a prop is ever priced above the cap (or below one minus it)."""
    cap = float(V88["p_cap"])
    return max(1.0 - cap, min(cap, float(p)))
