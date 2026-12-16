"""War Room learning loop v2: graded records, CLV and an honest walk-forward backtest.

Inputs already on the live site (pwa/data), so this runs in seconds and needs no API key:
  - learning.json["history"]: every pre-kick board row, graded against ESPN box scores by
    weekly_review (p = sim P(over), pp = each persona's P(over), op/up = last pre-kick prices,
    fl/fo/fu = first-seen line and prices, y = 1 if the over hit).
  - week-2026-09-review.json rows: the old Week 9 graded board (extra training data, sim only).
  - week-2026-NN-review.json "pow" / "botn": the War Room's own picks, graded.
  - pick-archive-2026-wNN.json "board": the last pre-kick capture, used as the closing line.

Walk-forward: for every graded week W after the first, the persona weights are fit (Hedge on Brier,
same as persona_grades) on weeks before W only, then W is scored out of sample. Nothing in W ever
touches the weights used to score W. The War Room is reported as "beats the plain sim" only when
its held-out ROI is higher on the same rows.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

MIN_EV = 0.04          # same gate as warroom.MIN_EV
MIN_POOLED = 0.53      # same gate as warroom.MIN_POOLED
ONE_SIDED_HOLD = 0.045 # assumed hold when the close shows one side only
SHRINK_K = 100.0       # pseudo-bets toward 50% when quoting a hit rate (small samples lie)
# Rough probability density per unit of line near the median (0.4 / sigma). A half-point move on
# receptions is worth far more than a half-yard on passing yards.
SIGMA = {"receptions": 2.0, "rec_yds": 25.0, "rush_yds": 22.0, "pass_yds": 55.0, "completions": 4.5,
         "pass_att": 6.0, "rush_att": 4.0, "pass_td": 0.9, "interceptions": 0.8, "rush_rec_yds": 30.0}


# ---------- price math ----------

def implied(price) -> float | None:
    if price is None:
        return None
    price = float(price)
    if price == 0:
        return None
    return 100.0 / (price + 100.0) if price > 0 else -price / (-price + 100.0)


def decimal(price) -> float | None:
    if price is None or float(price) == 0:
        return None
    price = float(price)
    return 1.0 + (price / 100.0 if price > 0 else 100.0 / -price)


def profit(price, win: bool) -> float | None:
    d = decimal(price)
    if d is None:
        return None
    return round(d - 1.0, 4) if win else -1.0


def novig(price_side, price_other) -> float | None:
    """Fair (no-vig) probability of one side. One-sided markets strip an assumed hold."""
    a = implied(price_side)
    if a is None:
        return None
    b = implied(price_other)
    if b is None:
        return a / (1.0 + ONE_SIDED_HOLD)
    return a / (a + b)


def fair_american(p: float | None) -> int | None:
    if p is None or p <= 0 or p >= 1:
        return None
    return int(round(-100.0 * p / (1.0 - p))) if p >= 0.5 else int(round(100.0 * (1.0 - p) / p))


def hold(price_a, price_b) -> float | None:
    a, b = implied(price_a), implied(price_b)
    return None if a is None or b is None else round(a + b - 1.0, 4)


def kelly_units(p: float, price, fraction: float = 0.25, cap: float = 1.0) -> float:
    """Fractional Kelly in units of bankroll-units, never above cap, never negative."""
    d = decimal(price)
    if d is None or p is None:
        return 0.0
    b = d - 1.0
    full = (b * p - (1.0 - p)) / b
    return round(max(0.0, min(cap, full * fraction)), 2)


def best_price(prices: dict) -> tuple[str | None, int | None]:
    """Line shopping: the book whose American price pays the most for the same side and line."""
    best = (None, None)
    for book, price in (prices or {}).items():
        d = decimal(price)
        if d is None:
            continue
        if best[1] is None or d > decimal(best[1]):
            best = (book, int(price))
    return best


def shrunk_rate(hits: int, n: int, prior: float = 0.5, k: float = SHRINK_K) -> float | None:
    if n <= 0:
        return None
    return round((hits + prior * k) / (n + k), 4)


def clv(stat: str, side: str, pick_line, pick_price, close_line, close_over, close_under) -> dict | None:
    """Closing line value of one bet.

    clv_pts = fair closing probability of the bet AT THE PICK'S LINE minus the pick price's break-even,
    in percentage points. Positive means the bet beat the close. A moved line is converted to probability
    with a per-stat density (coarse, documented in SIGMA). clv_ev is the expected return per unit at the
    closing fair probability.
    """
    if pick_price is None or pick_line is None or close_line is None:
        return None
    over = side in ("over", "yes")
    p_close = novig(close_over, close_under) if over else novig(close_under, close_over)
    if p_close is None:
        return None
    move = float(close_line) - float(pick_line)  # + means the line went up after the pick
    dens = 0.4 / SIGMA.get(stat, 10.0)
    shift = (move if over else -move) * dens     # line moving toward the bet makes the pick's line better
    p_at_pick_line = max(0.01, min(0.99, p_close + shift))
    be = implied(pick_price)
    d = decimal(pick_price)
    return {
        "clv_pts": round((p_at_pick_line - be) * 100.0, 2),
        "clv_ev": round(p_at_pick_line * d - 1.0, 4),
        "line_move": round(move if over else -move, 2),
        "close_line": close_line,
        "close_price": close_over if over else close_under,
    }


# ---------- blocks ----------

def _blank() -> dict:
    return {"n": 0, "wins": 0, "losses": 0, "units": 0.0, "clv": [], "brier": 0.0, "brier_n": 0}


def _bet(slot: dict, price, win: bool, clv_row: dict | None) -> None:
    gain = profit(price, win)
    if gain is None:
        return
    slot["n"] += 1
    slot["wins" if win else "losses"] += 1
    slot["units"] += gain
    if clv_row is not None:
        slot["clv"].append(clv_row["clv_pts"])


def _finish(slot: dict) -> dict:
    n = slot["n"]
    clvs = slot["clv"]
    out = {
        "n": n, "wins": slot["wins"], "losses": slot["losses"],
        "hit": None if not n else round(slot["wins"] / n, 3),
        "hit_shrunk": shrunk_rate(slot["wins"], n),
        "units": round(slot["units"], 2),
        "roi": None if not n else round(slot["units"] / n, 3),
        "clv_n": len(clvs),
        "clv": None if not clvs else round(sum(clvs) / len(clvs), 2),
        "clv_beat_pct": None if not clvs else round(sum(1 for c in clvs if c > 0) / len(clvs), 3),
    }
    if slot["brier_n"]:
        out["brier"] = round(slot["brier"] / slot["brier_n"], 4)
        out["brier_n"] = slot["brier_n"]
    return out


# ---------- data ----------

def _read(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def week9_rows(data_dir: Path) -> list[dict]:
    """Old Week 9 review rows mapped onto the history row shape (sim only, one price)."""
    doc = _read(Path(data_dir) / "week-2026-09-review.json", {}) or {}
    out = []
    for row in doc.get("rows") or []:
        if row.get("result") not in ("hit", "miss") or row.get("hit_p") is None or row.get("stat") == "anytime_td":
            continue
        side = row.get("side") or "over"
        hit_p = float(row["hit_p"])
        p_over = hit_p if side == "over" else 1.0 - hit_p
        won = row["result"] == "hit"
        y = 1.0 if (won == (side == "over")) else 0.0
        out.append({"stat": row.get("stat"), "p": round(p_over, 4), "nv": None, "y": y, "side": side, "player": row.get("player"),
                    "line": row.get("line"), "op": row.get("odds") if side == "over" else None,
                    "up": row.get("odds") if side == "under" else None, "src": "week9_review"})
    return out


def graded_history(data_dir: Path, include_week9: bool = True) -> dict[int, list[dict]]:
    learning = _read(Path(data_dir) / "learning.json", {}) or {}
    weeks: dict[int, list[dict]] = {}
    for week, rows in (learning.get("history") or {}).items():
        keep = [r for r in rows or [] if r.get("y") is not None and r.get("stat") != "anytime_td" and r.get("p") is not None]
        if keep:
            weeks[int(week)] = keep
    if include_week9 and 9 not in weeks:
        extra = week9_rows(data_dir)
        if extra:
            weeks[9] = extra
    return weeks


def _probs(row: dict) -> dict | None:
    from hub.persona_grades import persona_over_probs
    try:
        return persona_over_probs(row)
    except Exception:
        return None


def _row_clv(row: dict, side: str) -> dict | None:
    """First pre-kick capture (fl/fo/fu) vs the last one (line/op/up), for the side we bet."""
    if row.get("fl") is None:
        return None
    pick_price = row.get("fo") if side == "over" else row.get("fu")
    return clv(row.get("stat"), side, row.get("fl"), pick_price, row.get("line"), row.get("op"), row.get("up"))


# ---------- walk-forward backtest ----------

def walk_forward(weeks: dict[int, list[dict]]) -> dict:
    from hub.persona_grades import _fit
    from hub.warroom_brain import weights_for
    from hub.warroom_engines import CONSENSUS_KEYS, log_odds_pool
    order = sorted(weeks)
    prepared = {w: [(r, p) for r in weeks[w] for p in [_probs(r)] if p] for w in order}
    total = {"plain_sim": _blank(), "war_room": _blank(), "war_room_equal": _blank()}
    by_week = {}
    for i, week in enumerate(order):
        if i == 0:
            continue
        train = {str(w): [(r, p, float(r["y"])) for r, p in prepared[w]] for w in order[:i]}
        learned = _fit(train)
        slots = {"plain_sim": _blank(), "war_room": _blank(), "war_room_equal": _blank()}
        for row, probs in prepared[week]:
            y = float(row["y"])
            p_sim = float(row["p"])
            for name, w in (("war_room", weights_for({"weights": learned}, row["stat"])),
                            ("war_room_equal", {k: 0.25 for k in CONSENSUS_KEYS})):
                pooled, _ = log_odds_pool({k: {"p": probs[k]} for k in CONSENSUS_KEYS if k in probs}, w)
                for target in (slots[name], total[name]):
                    target["brier"] += (pooled - y) ** 2
                    target["brier_n"] += 1
                side = "over" if pooled >= 0.5 else "under"
                p_side = pooled if side == "over" else 1.0 - pooled
                price = row.get("op") if side == "over" else row.get("up")
                d = decimal(price)
                if d is None or p_side < MIN_POOLED or p_side * d - 1.0 < MIN_EV:
                    continue
                c = _row_clv(row, side)
                for target in (slots[name], total[name]):
                    _bet(target, price, (y == 1.0) == (side == "over"), c)
            for target in (slots["plain_sim"], total["plain_sim"]):
                target["brier"] += (p_sim - y) ** 2
                target["brier_n"] += 1
            side = "over" if p_sim >= 0.5 else "under"
            price = row.get("op") if side == "over" else row.get("up")
            c = _row_clv(row, side)
            for target in (slots["plain_sim"], total["plain_sim"]):
                _bet(target, price, (y == 1.0) == (side == "over"), c)
        by_week[str(week)] = {k: _finish(v) for k, v in slots.items()} | {"trained_on": order[:i]}
    return {"weeks": order, "tested": order[1:], "total": {k: _finish(v) for k, v in total.items()}, "by_week": by_week}


# ---------- persona records on the graded board ----------

def persona_records(weeks: dict[int, list[dict]], only: list[int] | None = None, lean: float = 0.03) -> dict:
    from hub.warroom_brain import KEYS
    out = {}
    for key in KEYS:
        slot = _blank()
        for week, rows in weeks.items():
            if only and week not in only:
                continue
            for row in rows:
                probs = _probs(row)
                if not probs or key not in probs:
                    continue
                p, y = probs[key], float(row["y"])
                slot["brier"] += (p - y) ** 2
                slot["brier_n"] += 1
                if abs(p - 0.5) < lean:
                    continue
                side = "over" if p > 0.5 else "under"
                price = row.get("op") if side == "over" else row.get("up")
                _bet(slot, price, (y == 1.0) == (side == "over"), _row_clv(row, side))
        out[key] = _finish(slot)
    return out


# ---------- the War Room's own picks ----------

def _close_row(archive: dict, pick: dict) -> dict | None:
    rows = ((archive.get("board") or {}).get(pick.get("game")) or {}).get("rows") or []
    same = [r for r in rows if r.get("player") == pick.get("player") and r.get("stat") == pick.get("stat")]
    if not same:
        return None
    book = (pick.get("book") or "").lower()
    for r in same:
        if r.get("line") == pick.get("line") and book and (r.get("book") or "").lower().startswith(book[:2]):
            return r
    for r in same:
        if r.get("line") == pick.get("line"):
            return r
    return same[0]


def graded_picks(data_dir: Path, weeks: list[int], season: int = 2026) -> dict:
    data_dir = Path(data_dir)
    personas: dict[str, dict] = {}
    botn = _blank()
    detail = []
    for week in weeks:
        review = _read(data_dir / f"week-{season}-{week:02d}-review.json", {}) or {}
        archive = _read(data_dir / f"pick-archive-{season}-w{week}.json", {}) or {}
        for pick in review.get("pow") or []:
            if pick.get("superseded") or pick.get("result") not in ("win", "loss"):
                continue
            close = _close_row(archive, pick)
            c = None if close is None else clv(pick.get("stat"), pick.get("side"), pick.get("line"), pick.get("price"),
                                                 close.get("line"), close.get("over"), close.get("under"))
            slot = personas.setdefault(pick.get("persona"), _blank())
            _bet(slot, pick.get("price"), pick["result"] == "win", c)
            detail.append({"week": week, "persona": pick.get("persona"), "pick": f"{pick.get('player')} {pick.get('stat')} {pick.get('side')} {pick.get('line')}",
                           "price": pick.get("price"), "result": pick["result"], "clv_pts": None if c is None else c["clv_pts"]})
        for pick in review.get("botn") or []:
            if pick.get("result") not in ("win", "loss"):
                continue
            close = _close_row(archive, pick)
            c = None if close is None else clv(pick.get("stat"), pick.get("side"), pick.get("line"), pick.get("price"),
                                                 close.get("line"), close.get("over"), close.get("under"))
            _bet(botn, pick.get("price"), pick["result"] == "win", c)
    per = {k: _finish(v) for k, v in personas.items()}
    every = _blank()
    for v in personas.values():
        for k in ("n", "wins", "losses"):
            every[k] += v[k]
        every["units"] += v["units"]
        every["clv"] += v["clv"]
    return {"personas": per, "all_persona_picks": _finish(every), "bet_of_the_night": _finish(botn), "picks": detail[-60:]}


# ---------- report ----------

def build_report(data_dir: Path, season: int = 2026) -> dict:
    data_dir = Path(data_dir)
    weeks = graded_history(data_dir)
    if len(weeks) < 2:
        return {"ready": False, "note": "Fewer than two graded weeks; nothing to hold out yet."}
    wf = walk_forward(weeks)
    tested = wf["tested"]
    plain, room, equal = wf["total"]["plain_sim"], wf["total"]["war_room"], wf["total"]["war_room_equal"]
    beats = bool(room["n"] and room["roi"] is not None and plain["roi"] is not None and room["roi"] > plain["roi"])
    small = room["n"] < 200
    label = f"{tested[0]}-{tested[-1]}" if len(tested) > 1 else str(tested[0])
    if beats:
        verdict = f"Held out Weeks {label} walk-forward: the War Room beat the plain sim on ROI ({room['roi']:+.1%} vs {plain['roi']:+.1%})."
    else:
        verdict = (f"Held out Weeks {label} walk-forward: the War Room did NOT beat the plain sim on ROI "
                   f"({0 if room['roi'] is None else room['roi']:+.1%} vs {0 if plain['roi'] is None else plain['roi']:+.1%}). Not trusted yet.")
    if small:
        verdict += f" Small sample ({room['n']} War Room bets); treat it as noise until it clears 200."
    clv_txt = "CLV not available" if room["clv"] is None else f"War Room CLV {room['clv']:+.2f} pts on {room['clv_n']} bets (first pre-kick capture vs the kickoff capture)"
    graded_weeks = [w for w in wf["weeks"] if w >= 10]
    try:
        from hub.warroom_brain import load_brain
        brain = load_brain(data_dir / "warroom_brain.json")
        from hub.warroom_brain import weights_for
        new_weights = {stat: weights_for(brain, stat) for stat in sorted(brain.get("weights") or {})}
    except Exception:
        new_weights = {}
    return {
        "ready": True,
        "season": season,
        "week": label,
        "held_out": True,
        "method": "walk-forward: weights fit on earlier weeks only, then the next week scored; repeated for every week",
        "training_weeks": wf["weeks"],
        "plain_sim": plain,
        "old_war_room": equal,
        "war_room": room,
        "war_room_equal_weights": equal,
        "by_week": wf["by_week"],
        "beats_plain_sim": beats,
        "trusted": beats and not small and (room["clv"] or 0) > 0,
        "persona_records": persona_records(weeks, only=graded_weeks),
        "persona_records_weeks": graded_weeks,
        "war_room_picks": graded_picks(data_dir, [w for w in graded_weeks], season),
        "weights": new_weights,
        "note": verdict + " " + clv_txt + ".",
    }


def refit_if_stale(data_dir: Path) -> dict:
    """Refit the persona weights when a new week is graded (persona_grades.ensure) or when the learning
    rate changed since the brain was last fit (the brain is stamped with the ETA it was fit at)."""
    from hub import persona_grades
    from hub.warroom_brain import ETA
    data_dir = Path(data_dir)
    result = persona_grades.ensure(data_dir)
    path = data_dir / "warroom_brain.json"
    brain = _read(path, {}) or {}
    if brain and brain.get("eta") != ETA:
        if not result.get("rebuilt"):
            result = persona_grades.rebuild(data_dir)
        brain = _read(path, {}) or {}
        if brain:
            brain["eta"] = ETA
            path.write_text(json.dumps(brain, separators=(",", ":")))
            result = {**result, "eta": ETA}
    return result


def refresh(data_dir: Path) -> dict:
    """Recompute the report, write warroom-backtest.json and patch warroom.json["backtest"]. Never raises."""
    data_dir = Path(data_dir)
    try:
        report = build_report(data_dir)
    except Exception as exc:
        return {"refreshed": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    if not report.get("ready"):
        return {"refreshed": False, "reason": report.get("note")}
    bt_path = data_dir / "warroom-backtest.json"
    old = _read(bt_path, {}) or {}
    if old.get("parlays") is not None:
        report["parlays"] = old["parlays"]
    bt_path.write_text(json.dumps(report, indent=1))
    room_path = data_dir / "warroom.json"
    doc = _read(room_path, None)
    if isinstance(doc, dict):
        doc["backtest"] = {k: report[k] for k in ("season", "week", "held_out", "method", "plain_sim", "old_war_room", "war_room",
                                                  "beats_plain_sim", "trusted", "weights", "note")}
        room_path.write_text(json.dumps(doc, separators=(",", ":")))
    return {"refreshed": True, "week": report["week"], "beats_plain_sim": report["beats_plain_sim"],
            "war_room": report["war_room"], "plain_sim": report["plain_sim"]}
