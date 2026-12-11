"""Passing-game guardrails for the matchup sim.

One rule: the QB's line is the reference. Receivers divide it up, they never
add to it.

  team targets      = 0.92-0.96 of QB attempts (0.94)
  team receptions   = QB completions
  team receiving yd = QB pass yards
  player catch rate and yards per catch stay inside position bands
  team pass yards   120-420, team carries 18-35

enforce_passing_guardrails() fixes the means before the sim runs.
reconcile_receiving_trial() makes every simulated game add up.
validate_sim() is what the test and the publish gate run on the output.
The JS twin lives in pwa/sim-engine.js.
"""

from __future__ import annotations

import math

KEEP = 0.94
# v88: margin 0.5 -> 1.0 so the QB yards lift cannot pin a receiver at the band edge.
# The mean-level fit stays this far inside each band; per-game noise in a 300+ trial sim moves averages a little.
YPR_MARGIN = 1.0
CATCH_MARGIN = 0.02
BAND_SLACK_YPR = 1.5
BAND_SLACK_CATCH = 0.08
SHARE_SD = 0.6
YPR_BAND = {"WR": (8.0, 17.0), "TE": (7.0, 14.0), "RB": (4.0, 11.0)}
CATCH_BAND = {"WR": (0.55, 0.82), "TE": (0.58, 0.85), "RB": (0.65, 0.92)}
QB_COMP_BAND = (0.55, 0.75)
QB_YPC_BAND = (8.0, 14.0)
PASS_YDS_BAND = (120.0, 420.0)
CARRY_BAND = (18.0, 35.0)
TGT_RATIO_BAND = (0.92, 0.96)
SKILL = ("WR", "TE", "RB")


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _num(value, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _inner(table: dict, pos: str, margin: float) -> tuple[float, float]:
    lo, hi = _band(table, pos)
    return lo + (margin if table is CATCH_BAND else 0.0), hi - (0.0 if table is CATCH_BAND else margin)


def _band(table: dict, pos: str) -> tuple[float, float]:
    return table.get(pos) or table["WR"]


def enforce_passing_guardrails(live: list[dict], qb: dict | None, label: str = "") -> list[str]:
    """Make the QB line and the receiver lines agree. Returns a log of what moved."""
    log: list[str] = []
    if qb is None or qb.get("_cal_att") is None:
        return log
    att = float(qb["_cal_att"])
    if att <= 0:
        return log
    comp = _num(qb.get("_cal_comp"), att * 0.645)
    rate = comp / att
    lo, hi = QB_COMP_BAND
    if rate < lo or rate > hi:
        fixed = att * _clamp(rate, lo, hi)
        log.append(f"{label} QB comp {comp:.1f}/{att:.1f} outside {lo:.0%}-{hi:.0%} -> {fixed:.1f}")
        comp = fixed
    pyd = _num(qb.get("_cal_pyd"), comp * 11.5)
    lo, hi = QB_YPC_BAND
    ypc = pyd / comp if comp > 0 else 0.0
    if comp > 0 and (ypc < lo or ypc > hi):
        fixed = comp * _clamp(ypc, lo, hi)
        log.append(f"{label} QB yds/comp {ypc:.1f} outside {lo}-{hi} -> pass yds {fixed:.1f}")
        pyd = fixed
    lo, hi = PASS_YDS_BAND
    if pyd < lo or pyd > hi:
        fixed = _clamp(pyd, lo, hi)
        log.append(f"{label} QB pass yds {pyd:.1f} outside {lo:.0f}-{hi:.0f} -> {fixed:.1f}")
        pyd = fixed
    qb["_cal_comp"] = comp
    qb["_cal_pyd"] = pyd

    skill = [p for p in (live or []) if p.get("pos") in SKILL and p.get("status") != "out"]
    pool = [p for p in skill if _num(p.get("_weight")) > 0 or _num(p.get("_cal_rec")) > 0]
    if pool:
        _fit_receivers(pool, qb, att, comp, pyd, label, log)
    _guard_carries(live, qb, label, log)
    return log


def _fit_receivers(pool: list[dict], qb: dict, att: float, comp: float, pyd: float, label: str, log: list[str]) -> None:
    budget = att * KEEP
    weights = []
    for player in pool:
        w = _num(player.get("_weight"))
        if w <= 0:
            w = _num(player.get("_cal_rec")) / max(0.5, _num(player.get("catch"), 0.64))
        weights.append(max(0.0, w))
    total_w = sum(weights)
    if total_w <= 0:
        return
    weights = [w * budget / total_w for w in weights]

    catch = []
    for player in pool:
        lo, hi = _inner(CATCH_BAND, player.get("pos"), CATCH_MARGIN)
        catch.append(_clamp(_num(player.get("catch"), 0.64), lo, hi))
    scale = 1.0
    recs = [w * c for w, c in zip(weights, catch)]
    for _ in range(8):
        raw = sum(w * c for w, c in zip(weights, catch)) * scale
        if raw <= 0:
            break
        scale *= comp / raw
        recs = []
        for player, w, c in zip(pool, weights, catch):
            lo, hi = _inner(CATCH_BAND, player.get("pos"), CATCH_MARGIN)
            recs.append(_clamp(w * c * scale, w * lo, w * hi))
        got = sum(recs)
        if abs(got - comp) < 1e-3:
            break
        scale *= comp / got
    got = sum(recs)
    if abs(got - comp) > 0.05:
        log.append(f"{label} receptions {got:.1f} cannot reach completions {comp:.1f}; completions set to {got:.1f}")
        comp = got
        qb["_cal_comp"] = comp

    # Yards per catch start from each player's own rate. The calibrated yards were stretched by the
    # target rescale upstream, so they only nudge it.
    basis = []
    for player, rec in zip(pool, recs):
        lo, hi = _inner(YPR_BAND, player.get("pos"), YPR_MARGIN)
        cal_rec = _num(player.get("_cal_rec"))
        cal_yds = _num(player.get("_cal_yds"))
        from_cal = _clamp(cal_yds / cal_rec, lo, hi) if cal_rec > 0.05 and cal_yds > 0 else None
        from hub.v88 import V88
        trim = float(V88["te_ypr"]) if player.get("pos") == "TE" else float(V88["rb_ypr"]) if player.get("pos") == "RB" else 1.0
        model = _clamp(_num(player.get("_ypr"), 11.0) * trim, lo, hi)
        basis.append(model if from_cal is None else _clamp(0.8 * model + 0.2 * from_cal, lo, hi))
    sy = 1.0
    yprs = list(basis)
    for _ in range(8):
        raw = sum(r * b for r, b in zip(recs, basis)) * sy
        if raw <= 0:
            break
        sy *= pyd / raw
        yprs = []
        for player, b in zip(pool, basis):
            lo, hi = _inner(YPR_BAND, player.get("pos"), YPR_MARGIN)
            yprs.append(_clamp(b * sy, lo, hi))
        got = sum(r * y for r, y in zip(recs, yprs))
        if abs(got - pyd) < 1e-2:
            break
        sy *= pyd / got
    yds = [r * y for r, y in zip(recs, yprs)]
    got_y = sum(yds)
    if abs(got_y - pyd) > 0.5:
        log.append(f"{label} receiver yards {got_y:.1f} cannot reach QB pass yards {pyd:.1f}; pass yards set to {got_y:.1f}")
        qb["_cal_pyd"] = got_y

    before = sum(_num(p.get("_cal_yds")) for p in pool)
    if abs(before - pyd) > 0.06 * pyd:
        log.append(f"{label} receiver yards {before:.0f} vs QB {pyd:.0f}: normalized")
    for player, w, rec, ypr in zip(pool, weights, recs, yprs):
        player["_weight"] = w
        player["_cal_rec"] = rec
        player["_cal_yds"] = rec * ypr


def _guard_carries(live: list[dict], qb: dict | None, label: str, log: list[str]) -> None:
    backs = [p for p in (live or []) if p.get("pos") == "RB" and p.get("status") != "out"]
    qb_rush = _num((qb or {}).get("_gadget"))
    rb = sum(_num(p.get("_gadget")) for p in backs)
    team = rb + qb_rush
    lo, hi = CARRY_BAND
    if rb <= 0 or lo <= team <= hi:
        return
    want = _clamp(team, lo, hi)
    scale = max(0.05, (want - qb_rush) / rb)
    log.append(f"{label} team carries {team:.1f} outside {lo:.0f}-{hi:.0f} -> {want:.1f}")
    for player in backs:
        if player.get("_gadget"):
            player["_gadget"] = float(player["_gadget"]) * scale


def _apportion(total: int, weights: list[float]) -> list[int]:
    if total <= 0 or not weights:
        return [0] * len(weights)
    pool = sum(weights)
    if pool <= 0:
        weights = [1.0] * len(weights)
        pool = float(len(weights))
    exact = [total * w / pool for w in weights]
    base = [int(v) for v in exact]
    left = total - sum(base)
    order = sorted(range(len(weights)), key=lambda i: (exact[i] - base[i], -i), reverse=True)
    for i in order[:left]:
        base[i] += 1
    return base


def reconcile_receiving_trial(skill: list[dict], qb: dict | None, trial: int, rng) -> None:
    """Receivers add up to the QB in this simulated game."""
    if qb is None or not skill or not qb.get("box"):
        return
    box = qb["box"]
    comp = int(round(box["comp"][trial]))
    pyd = float(box["pyd"][trial])
    att = int(round(box["att"][trial]))
    means = [max(0.0, _num(p.get("_cal_rec"))) for p in skill]
    # Who catches the ball this game: each player's share moves around his own mean.
    shares = []
    for mean in means:
        z = math.sqrt(-2.0 * math.log(max(1e-12, rng()))) * math.cos(2.0 * math.pi * rng())
        shares.append(mean * math.exp(SHARE_SD * z - 0.5 * SHARE_SD * SHARE_SD))
    new_rec = _apportion(comp, shares if sum(shares) > 0 else means)
    yds = []
    for i, player in enumerate(skill):
        count = new_rec[i]
        if count <= 0:
            yds.append(0.0)
            continue
        cal_rec = _num(player.get("_cal_rec"))
        ypr = _num(player.get("_cal_yds")) / cal_rec if cal_rec > 0.05 else 11.0
        sd = 0.55 / math.sqrt(max(1, count))
        z = math.sqrt(-2.0 * math.log(max(1e-12, rng()))) * math.cos(2.0 * math.pi * rng())
        yds.append(count * ypr * math.exp(sd * z - 0.5 * sd * sd))
    total_y = sum(yds)
    scale = pyd / total_y if total_y > 0 else 0.0
    misses = max(0, int(round(att * KEEP)) - comp)
    miss_w = []
    for i, p in enumerate(skill):
        w, r = _num(p.get("_weight")), _num(p.get("_cal_rec"))
        c = _clamp(r / w, 0.3, 0.95) if w > 0 and r > 0 else 0.62
        miss_w.append(new_rec[i] * (1.0 - c) / c + 0.05 * max(0.0, w - r) + 1e-6)
    extra = [0] * len(skill)
    if misses:
        pool = sum(miss_w)
        for _ in range(misses):
            pick = rng() * pool
            acc = 0.0
            chosen = len(skill) - 1
            for i, w in enumerate(miss_w):
                acc += w
                if pick <= acc:
                    chosen = i
                    break
            extra[chosen] += 1
    for i, player in enumerate(skill):
        player["box"]["rec"][trial] = float(new_rec[i])
        player["box"]["cyd"][trial] = yds[i] * scale
        player["box"]["tgt"][trial] = float(new_rec[i] + extra[i])


def _mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def validate_sim(sim: dict, label: str = "") -> list[str]:
    """Violations in a simulate_matchup result. Empty means clean."""
    bad: list[str] = []
    for key in ("away", "home"):
        side = (sim or {}).get(key) or {}
        tag = f"{label} {key}".strip()
        players = side.get("players") or []
        qbs = [p for p in players if p.get("pos") == "QB"]
        qb = max(qbs, key=lambda p: p.get("att") or 0.0) if qbs else None
        if qb is None or (qb.get("att") or 0.0) < 5:
            continue
        att, comp, pyd = float(qb["att"]), float(qb["comp"]), float(qb["passYds"])
        skill = [p for p in players if p.get("pos") in SKILL]
        tgt = sum(float(p.get("targets") or 0.0) for p in skill)
        rec = sum(float(p.get("rec") or 0.0) for p in skill)
        yds = sum(float(p.get("recYds") or 0.0) for p in skill)
        car = sum(float(p.get("carries") or 0.0) for p in players if p.get("pos") in ("RB", "QB"))
        if abs(yds - pyd) > max(3.0, 0.03 * pyd):
            bad.append(f"{tag}: receivers {yds:.1f} yds vs QB {pyd:.1f}")
        if abs(rec - comp) > max(0.3, 0.03 * comp):
            bad.append(f"{tag}: receptions {rec:.1f} vs completions {comp:.1f}")
        ratio = tgt / att if att else 0.0
        if not (TGT_RATIO_BAND[0] - 0.02 <= ratio <= TGT_RATIO_BAND[1] + 0.02):
            bad.append(f"{tag}: targets {tgt:.1f} / attempts {att:.1f} = {ratio:.3f}")
        if not (PASS_YDS_BAND[0] <= pyd <= PASS_YDS_BAND[1]):
            bad.append(f"{tag}: pass yards {pyd:.1f}")
        if not (CARRY_BAND[0] - 0.5 <= car <= CARRY_BAND[1] + 0.5):
            bad.append(f"{tag}: carries {car:.1f}")
        for p in skill:
            pos = p.get("pos")
            r, t, y = float(p.get("rec") or 0.0), float(p.get("targets") or 0.0), float(p.get("recYds") or 0.0)
            if r >= 1.0:
                lo, hi = _band(YPR_BAND, pos)
                ypr = y / r
                if ypr < lo - BAND_SLACK_YPR or ypr > hi + BAND_SLACK_YPR:
                    bad.append(f"{tag}: {p.get('name')} {pos} {ypr:.1f} yds/rec (band {lo:g}-{hi:g})")
            if t >= 1.5:
                lo, hi = _band(CATCH_BAND, pos)
                cr = r / t
                if cr < lo - BAND_SLACK_CATCH or cr > hi + BAND_SLACK_CATCH:
                    bad.append(f"{tag}: {p.get('name')} {pos} catch {cr:.0%} (band {lo:.0%}-{hi:.0%})")
    return bad
