"""Plain-English "why" for every War Room pick, built only from numbers on the card.

Templates come first and always work. Gemini may polish a draft later, but a
polished line is rejected if it carries a number that is not in the facts.
"""

from __future__ import annotations

import re

STAT_WORDS = {
    "pass_yds": "passing yards", "pass_td": "passing TDs", "pass_att": "pass attempts",
    "completions": "completions", "rush_yds": "rushing yards", "rush_att": "carries",
    "rec_yds": "receiving yards", "receptions": "receptions", "rec_td": "receiving TDs",
    "anytime_td": "anytime TD", "interceptions": "interceptions",
}
VS_KEYS = {
    "pass_yds": "pass_yds", "pass_td": "pass_td", "rush_yds": "rush_yds", "rush_att": "car",
    "rec_yds": "rec_yds", "receptions": "rec", "anytime_td": "td",
}
INDOOR = {"indoor", "dome", "canopy", "closed", "retractable"}


def _f(value, digits: int = 1):
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _pct(value):
    v = _f(value, 4)
    return None if v is None else round(v * 100, 1)


def _price(value):
    try:
        v = int(value)
    except (TypeError, ValueError):
        return "n/a"
    return f"+{v}" if v > 0 else str(v)


def pick_label(packet: dict, side: str | None = None) -> str:
    side = side or packet.get("chosen_side") or "over"
    stat = STAT_WORDS.get(packet.get("stat") or "", packet.get("stat") or "")
    if packet.get("stat") == "anytime_td":
        return f"{packet.get('player')} anytime TD"
    return f"{packet.get('player')} {side} {packet.get('line')} {stat}"


def _wants_more(side: str) -> bool:
    return side in {"over", "yes"}


def dvp_clause(packet: dict) -> str | None:
    """Defense vs position, cited only when it matches the market and the rank is notable."""
    d = packet.get("dvp") if isinstance(packet.get("dvp"), dict) else None
    if not d or not d.get("note"):
        return None
    stat, group = str(packet.get("stat") or ""), str(d.get("group") or "")
    fits = (group.endswith("_REC") and stat in {"rec_yds", "receptions", "rec_td"}) or \
           (group == "RB_RUSH" and stat.startswith("rush")) or \
           (group == "QB_PASS" and (stat.startswith("pass") or stat in {"completions", "interceptions"}))
    rank = d.get("rank") or 16
    if not fits or 6 < rank < 27:
        return None
    mult = d.get("mult")
    note = d["note"].replace("/g", " a game")
    if not isinstance(mult, (int, float)) or abs(mult - 1) < 0.02:
        return note
    helps = (mult > 1) == _wants_more(packet.get("chosen_side") or "over")
    if helps:
        return note + f", so his own rate gets a x{mult:.2f} matchup factor in the sim"
    return note + f", which cuts against the {packet.get('chosen_side') or 'pick'}, but the sim already carries that x{mult:.2f} factor and still lands here"


def reasons_for(packet: dict) -> list[str]:
    """Concrete, data-backed reasons, strongest first. Nothing here is invented."""
    side = packet.get("chosen_side") or "over"
    out = []
    mean, line = _f(packet.get("sim_mean"), 1), _f(packet.get("line"), 1)
    sim_p, novig = _pct(packet.get("sim_p_side")), _pct(packet.get("novig"))
    if mean is not None and line is not None and packet.get("stat") != "anytime_td":
        gap = round(mean - line, 1)
        lean = (gap > 0) == _wants_more(side)
        if gap == 0:
            out.append(f"the sim averages {mean}, right on the {line} line, so this is a price play")
        else:
            out.append(f"the sim averages {mean} against a {line} line ({'+' if gap > 0 else ''}{gap}){'' if lean else ', so the median case is close'}")
    if sim_p is not None and novig is not None:
        out.append(f"the sim hits the {side} {sim_p}% of the time while the no-vig price says {novig}%")
    raw = _pct(packet.get("sim_p_raw"))
    if raw is not None and sim_p is not None and abs(raw - sim_p) >= 1.0:
        out.append(f"the raw sim said {raw}%, and the graded-week review trims it to {sim_p}% for this market")
    vs = packet.get("vs_opp") or {}
    key = VS_KEYS.get(packet.get("stat") or "")
    games = packet.get("vs_opp_games")
    if key and isinstance(vs, dict) and vs.get(key) is not None and games:
        out.append(f"he's averaged {_f(vs[key])} {STAT_WORDS.get(packet.get('stat'), '')} in {_games(games)} vs {packet.get('opp')}")
    if packet.get("defense_rank"):
        out.append(f"{packet.get('opp')} ranks {packet['defense_rank']}")
    dvp = dvp_clause(packet)
    if dvp:
        out.insert(min(1, len(out)), dvp)
    tgt, car = _f(packet.get("proj_targets")), _f(packet.get("proj_carries"))
    stat = packet.get("stat") or ""
    if stat in {"rec_yds", "receptions", "rec_td"} and tgt:
        out.append(f"the volume model projects {tgt} targets")
    elif stat.startswith("rush") and car:
        out.append(f"the volume model projects {car} carries")
    mates = packet.get("teammates_out") or []
    if mates and stat not in {"pass_yds"}:
        out.append(f"the sim already removed {len(mates)} ruled-out teammates ({', '.join(mates[:2])}) and handed their work to whoever is active")
    ol = _f(packet.get("ol_edge"))
    if ol is not None and abs(ol) >= 5:
        out.append(f"his line has a {'+' if ol > 0 else ''}{ol} pass-block vs pass-rush edge in the trenches")
    wind = _f(packet.get("wind_mph"), 0)
    roof = str(packet.get("roof") or "")
    if roof in INDOOR:
        out.append("it's indoors, so weather is not a factor")
    elif wind is not None and wind >= 12:
        out.append(f"wind is forecast at {int(wind)} mph, which trims passing")
    total = _f(packet.get("total"))
    if total:
        out.append(f"the game total is {total}")
    return out


def risk_for(packet: dict, consensus_p=None) -> str:
    side = packet.get("chosen_side") or "over"
    status = packet.get("injury_status")
    if status:
        return f"Risk: he's listed {status}, so check the final inactives before kickoff."
    games = packet.get("vs_opp_games")
    if not games or games < 3:
        return "Risk: there is little history vs this opponent, so the number leans on the sim alone."
    wind = _f(packet.get("wind_mph"), 0)
    if wind is not None and wind >= 15 and str(packet.get("roof") or "") not in INDOOR:
        return f"Risk: {int(wind)} mph wind can swing a game script fast."
    p = _pct(consensus_p if consensus_p is not None else packet.get("sim_p_side"))
    if p is not None:
        return f"Risk: even at {p}%, this {side} misses about {round(100 - p, 1)}% of the time. No locks."
    return "Risk: one game is noisy. No locks."


def _ev_at(p, price):
    try:
        from hub.odds import ev_per_unit
        return round(ev_per_unit(float(p), int(price)) * 100, 1)
    except (TypeError, ValueError):
        return None


def _breakeven(price):
    try:
        from hub.odds import implied_prob
        return round(implied_prob(int(price)) * 100, 1)
    except (TypeError, ValueError):
        return None


def numbers_line(engine: dict, packet: dict) -> str:
    """The card's hard numbers in one sentence: line, price, sim mean, hit %, no-vig %, EV."""
    side = packet.get("chosen_side") or "over"
    if engine.get("pick_side") in {"over", "under"} and engine.get("pick_price") is not None:
        # Big Buck Hunter's own side and price (his side can differ from the board side).
        proj = engine.get("proj") or {}
        bits = [f"line {packet.get('line')}", f"price {_price(engine['pick_price'])} at {packet.get('book') or 'the book'}"]
        if proj.get("proj") is not None:
            bits.append(f"my projection {proj['proj']:g} (L3 {proj['l3']:g}, season {proj['season']:g})")
        bits.append(f"my number {_pct(engine.get('pick_p'))}% on the {engine['pick_side']}")
        if engine.get("pick_ev") is not None:
            e = round(engine["pick_ev"] * 100, 1)
            bits.append(f"EV {'+' if e > 0 else ''}{e}% per unit")
        return "My numbers: " + ", ".join(bits) + "."
    bits = []
    if packet.get("stat") != "anytime_td" and packet.get("line") is not None:
        bits.append(f"line {packet.get('line')}")
    bits.append(f"price {_price(packet.get('chosen_price'))} at {packet.get('book') or 'the book'}")
    mean = _f(packet.get("sim_mean"), 2)
    if mean is not None:
        bits.append(f"sim mean {mean}")
    sim = _pct(packet.get("sim_p_side"))
    if sim is not None:
        bits.append(f"sim hit {sim}% on the {side}")
    novig = _pct(packet.get("novig"))
    if novig is not None:
        bits.append(f"no-vig {novig}%")
    p = _pct(engine.get("p"))
    if p is not None:
        bits.append(f"my number {p}%")
    ev = _ev_at(engine.get("p"), packet.get("chosen_price"))
    if ev is not None:
        bits.append(f"EV {'+' if ev > 0 else ''}{ev}% per unit at my number")
    return "My numbers: " + ", ".join(bits) + "."


def _voice_reasons(key: str, engine: dict, packet: dict) -> list[str]:
    p = _pct(engine.get("p"))
    agrees = engine.get("stance") == (packet.get("chosen_side") or "over")
    novig = _pct(packet.get("novig"))
    sim = _pct(packet.get("sim_p_side"))
    base = reasons_for(packet)
    games = packet.get("vs_opp_games") or 0
    if key == "professor":
        sample = f"{_games(games, 'head-to-head game')}" if games else "no head-to-head games"
        raw = _pct(packet.get("sim_p_raw"))
        raw = sim if raw is None else raw
        lead = [f"the raw sim says {raw}%, and after the review blend and shrinking toward the {novig}% market with {sample} I land on {p}%"]
        lead += [r for r in base if r.startswith("he's averaged") or r.startswith("the sim averages")][:2]
    elif key == "alpha" and engine.get("brief"):
        lead = [engine["brief"]]
        if packet.get("books_note"):
            lead.append(packet["books_note"])
    elif key == "alpha":
        be = _breakeven(packet.get("chosen_price"))
        lead = [f"the book hung {_price(packet.get('chosen_price'))}, which only needs {be}% to break even, and I've got it at {p}%"]
        if agrees:
            lead.append(f"the market's no-vig {novig}% is asleep at the wheel")
        else:
            lead.append(f"the market's {novig}% no-vig isn't far enough off for me to swing")
        if packet.get("books_note"):
            lead.append(packet["books_note"])
    elif key == "actuary":
        lo, hi = _pct(engine.get("lo")), _pct(engine.get("hi"))
        edge_lo = _pct(engine.get("edge_lo"))
        lead = [f"I priced the worst case first: my band runs {lo}% to {hi}%"]
        if edge_lo is not None:
            lead.append(f"at the {lo}% floor the EV is {edge_lo}% per unit, so it {'still clears' if edge_lo >= 0 else 'does NOT clear'} my floor")
    elif key == "nick_notes":
        note = engine.get("reason") or engine.get("note") or "Nick's notes have no tag on this player"
        lead = [note.replace("Nick's notes: ", "", 1) if note.startswith("Nick's notes: ") else note]
        if engine.get("small_stake"):
            lead.append("this is a small-stake only")
        if engine.get("under_rule"):
            lead.append("the notes clearly point to the under")
    else:
        delta = _f(engine.get("delta"), 3)
        lead = [r for r in base if any(word in r for word in ("trenches", "wind", "indoors", "teammates", "projects", "ranks", "total"))][:3]
        if delta:
            lead.insert(0, f"the film adjustments move the sim {'+' if delta > 0 else ''}{round(delta * 100, 1)} points")
        elif not lead:
            lead = ["nothing on the injury report, trenches or weather moves this off the sim"]
    new = _new_input_reason(key, engine, packet)
    if new:
        lead.insert(0 if key in {"coordinator", "alpha"} else 1, new)
    dvp = dvp_clause(packet)
    if dvp and dvp not in lead:
        lead.insert(min(1, len(lead)), dvp)
    reasons = [r for r in lead if r][:4]
    for extra in base:
        if len(reasons) >= 3:
            break
        if extra not in reasons:
            reasons.append(extra)
    return reasons


def _games(n, word: str = "game") -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return f"{n} {word}s"
    return f"{n} {word}" + ("" if n == 1 else "s")


def context_clause(packet: dict, leg: bool = False) -> str | None:
    """One clause for the house picks: who is out and how this player's volume moved, else the market move."""
    try:
        packet = packet or {}
        out = packet.get("team_out_volume") or []
        vac = packet.get("vacuum") if isinstance(packet.get("vacuum"), dict) else {}
        tgt, car = float(vac.get("tgt") or 0.0), float(vac.get("car") or 0.0)
        bits = []
        if out:
            names = " and ".join(str(o.get("name")) for o in out[:2])
            games = len(packet.get("games_without") or [])
            clause = f"with {names} out, the {_games(games)} his club played without {'them' if len(out) > 1 else 'him'} {'moves' if games == 1 else 'move'} his volume"
            moves = []
            if abs(tgt) >= 0.5:
                moves.append(f"{tgt:+.1f} targets")
            if abs(car) >= 1.0:
                moves.append(f"{car:+.1f} carries")
            bits.append(clause + (" " + " and ".join(moves) + " a game" if moves else " barely at all"))
        mv = packet.get("line_move") if isinstance(packet.get("line_move"), dict) else None
        if mv and isinstance(mv.get("toward_steps"), (int, float)) and mv["toward_steps"] != 0:
            a = mv.get("from", mv.get("from_price")); b = mv.get("to", mv.get("to_price"))
            if leg:
                bits.append(f"his {'line' if mv.get('kind') == 'line' else 'price'} moved {a} to {b}, {'with' if mv['toward_steps'] > 0 else 'against'} this leg")
            else:
                bits.append(f"the market moved {'with' if mv['toward_steps'] > 0 else 'against'} this side since our first capture ({a} to {b})")
        return (", and " if leg else "; ").join(bits) if bits else None
    except Exception:
        return None


def _new_input_reason(key: str, engine: dict, packet: dict) -> str | None:
    """One first-person line from the inputs each persona now reads on its own (role vacuum, market move)."""
    try:
        vac = packet.get("vacuum") if isinstance(packet.get("vacuum"), dict) else {}
        out = packet.get("team_out_volume") or []
        n = int(vac.get("n") or 0)
        tgt, car = float(vac.get("tgt") or 0.0), float(vac.get("car") or 0.0)
        moved = abs(tgt) >= 0.5 or abs(car) >= 1.0
        if key == "coordinator" and out:
            names = " and ".join(str(o.get("name")) for o in out[:2])
            games = len(packet.get("games_without") or [])
            line = f"with {names} out, I checked the {_games(games)} this club played without {'them' if len(out) > 1 else 'him'}"
            if moved:
                bits = []
                if abs(tgt) >= 0.5:
                    bits.append(f"{tgt:+.1f} targets")
                if abs(car) >= 1.0:
                    bits.append(f"{car:+.1f} carries")
                line += f", and his volume moves {' and '.join(bits)} a game"
            else:
                line += ", and his own volume barely moves"
            if packet.get("qb1_out"):
                line += "; the starting QB is out too"
            return line
        if key == "alpha":
            mv = packet.get("line_move") if isinstance(packet.get("line_move"), dict) else None
            if mv and isinstance(mv.get("toward_steps"), (int, float)) and mv["toward_steps"] != 0:
                a = mv.get("from", mv.get("from_price")); b = mv.get("to", mv.get("to_price"))
                side = "with" if mv["toward_steps"] > 0 else "against"
                return f"the market moved {side} this side since our first capture ({a} to {b})"
            return None
        if key in {"professor", "actuary"} and moved and out:
            names = " and ".join(str(o.get("name")) for o in out[:2])
            if n < 4:
                return f"his role changed with {names} out and there {'is' if n == 1 else 'are'} only {_games(n)} of history on it, so I {'shrink harder' if key == 'professor' else 'widen my band'}"
            if key == "professor":
                return f"his role changed with {names} out, and {_games(n)} without {'them' if len(out) > 1 else 'him'} back the new volume"
    except Exception:
        return None
    return None


OPEN = {
    "professor": ("Class is in session. ", "The distribution doesn't care how you feel."),
    "alpha": ("", "Trophy alts only. Thank you, books, I'll take the lunch money."),
    "actuary": ("Let me be the adult here. ", "Survive first, then compound."),
    "coordinator": ("I went to the film. ", "Football is played on the field, not the spreadsheet."),
    "nick_notes": ("", "If I didn't write it down, I don't bet it."),
}


def persona_why(key: str, engine: dict, packet: dict) -> str:
    """First person, in the persona's voice, with the card's real numbers and one risk line."""
    if key == "nick_notes":
        reason = engine.get("reason") or engine.get("note") or "Nick's notes: no specific tag on this player"
        stance = engine.get("stance") or "pass"
        side = stance if stance != "pass" else (packet.get("chosen_side") or "over")
        label = pick_label(packet, side if stance != "pass" else None)
        extra = " Small stake only." if engine.get("small_stake") else ""
        if stance == "pass":
            return reason + f" So I'm passing on {label}." + extra
        if stance == "under":
            return reason + f" That's an under: {label}." + extra
        return reason + f" I take {label}." + extra
    if key == "alpha" and engine.get("pick_side") in {"over", "under"} and engine.get("brief"):
        label = pick_label(packet, engine["pick_side"])
        pp, ev = _pct(engine.get("pick_p")), engine.get("pick_ev")
        reasons = _voice_reasons(key, engine, packet)
        pre, motto = OPEN.get(key, ("", ""))
        if (ev or 0) > 0 and (engine.get("pick_p") or 0) >= 0.53:
            tail = "; small stakes only on the alt" if engine.get("small_stake") else ""
            open_ = f"I'm hunting {label} at {pp}%{tail}, because "
        else:
            reasons = [f"my {pp}% and the EV don't clear my bar"] + reasons[:3]
            open_ = f"I'm passing on {label} because "
        return pre + open_ + _join(reasons) + ". " + numbers_line(engine, packet) + " " + risk_for(packet, engine.get("pick_p")) + (" " + motto if motto else "")
    label = pick_label(packet)
    stance = engine.get("stance") or "pass"
    p = _pct(engine.get("p"))
    reasons = _voice_reasons(key, engine, packet)
    pre, motto = OPEN.get(key, ("", ""))
    if stance == "pass":
        reasons = [f"{p}% is under my 53% bar to bet it"] + reasons[:3]
        open_ = f"I'm passing on {label} because "
    elif stance != (packet.get("chosen_side") or "over"):
        open_ = f"I'm against {label} ({stance}, {p}%) because "
    else:
        open_ = f"I picked {label} at {p}% because "
    return pre + open_ + _join(reasons) + ". " + numbers_line(engine, packet) + " " + risk_for(packet, engine.get("p")) + (" " + motto if motto else "")


def _potw_score(key: str, engine: dict, packet: dict):
    ev = _ev_at(engine.get("p"), packet.get("chosen_price"))
    p = float(engine.get("p") or 0)
    if key == "professor":
        return (p, ev or -99)
    if key == "alpha":
        if engine.get("pick_ev") is not None:
            return (engine["pick_ev"] * 100, float(engine.get("pick_p") or p))
        return (ev if ev is not None else -99, p)
    if key == "actuary":
        lo = engine.get("edge_lo")
        return (lo if isinstance(lo, (int, float)) else -99, p)
    if key == "nick_notes":
        # Overs first. Unders only score when a note clearly points there.
        over_boost = 1 if engine.get("stance") in {"over", "yes"} else (0.2 if engine.get("under_rule") else -1)
        return (over_boost, float(engine.get("p_over") or p), engine.get("edge_lo") if isinstance(engine.get("edge_lo"), (int, float)) else -99)
    return (float(engine.get("delta") or 0), p)


def picks_of_week(cards: list[dict]) -> dict:
    """Each persona names its own Pick of the Week from the War Room cards, with a why in its voice.

    A persona only picks a card where it agrees with the side and its own EV is positive.
    The Actuary also needs its low band to clear. If nothing qualifies it says so and names
    its closest lean at the thin 0.03u cap instead of pretending.
    """
    out = {}
    taken = set()
    try:
        from hub.warroom_engines import PERSONAS
    except Exception:
        PERSONAS = {}
    for key in tuple(PERSONAS) or ("professor", "alpha", "actuary", "coordinator"):
        pool = []
        for card in cards or []:
            packet = card.get("packet") or {}
            engine = (card.get("personas") or {}).get(key) or {}
            if engine.get("p") is None or packet.get("chosen_price") is None:
                continue
            pool.append((card, packet, engine))
        if not pool:
            continue
        if key == "nick_notes":
            side_ok = [(c, pk, e) for c, pk, e in pool if e.get("stance") in {"over", "yes"}]  # v88: never an under
            # Prefer a positive EV on the side the notes actually take.
            scored = []
            for item in side_ok:
                pk, e = item[1], item[2]
                price = pk.get("over_price") if e.get("stance") in {"over", "yes"} else pk.get("under_price")
                ev = _ev_at(e.get("p_over") if e.get("stance") in {"over", "yes"} else (1 - (e.get("p_over") or 0.5)), price if price is not None else pk.get("chosen_price"))
                if ev is None or ev > 0:
                    scored.append(item)
            side_ok = scored or side_ok
        elif key == "alpha":
            # His own side and price (overs first; an under only when the over has no edge).
            side_ok = [(c, pk, e) for c, pk, e in pool if (e.get("pick_ev") or 0) > 0 and e.get("pick_side")]
            if not side_ok:
                side_ok = [(c, pk, e) for c, pk, e in pool if not e.get("pick_side") and e.get("stance") == (pk.get("chosen_side") or "over") and (_ev_at(e.get("p"), pk.get("chosen_price")) or 0) > 0]
        else:
            side_ok = [(c, pk, e) for c, pk, e in pool if e.get("stance") == (pk.get("chosen_side") or "over") and (_ev_at(e.get("p"), pk.get("chosen_price")) or 0) > 0]
        if key == "actuary":
            side_ok = [(c, pk, e) for c, pk, e in side_ok if isinstance(e.get("edge_lo"), (int, float)) and e["edge_lo"] >= 0]
        forced = not side_ok
        if forced and key == "nick_notes":
            continue  # no notes-backed play: skip the week rather than force an untagged pick
        ranked = sorted(side_ok or pool, key=lambda t: _potw_score(key, t[2], t[1]), reverse=True)
        # Each bot brings its own pick when it has another qualifying one; otherwise it shares.
        fresh = [t for t in ranked if t[1].get("id") not in taken]
        card, packet, engine = (fresh or ranked)[0]
        taken.add(packet.get("id"))
        label = pick_label(packet, engine.get("pick_side") if key == "alpha" else None)
        pre, motto = OPEN.get(key, ("", ""))
        reasons = _voice_reasons(key, engine, packet)
        if forced:
            open_ = f"Nothing on this week's board clears both my 53% bar and my EV test, so I won't fake a Pick of the Week. My closest lean is {label}, max 0.03u, because "
        else:
            open_ = f"My Pick of the Week is {label}. I picked this because "
        why = pre + open_ + _join(reasons) + ". " + numbers_line(engine, packet) + " " + risk_for(packet, engine.get("p"))
        try:
            from hub.learning import persona_lesson
            lesson = persona_lesson(key)
        except Exception:
            lesson = None
        if lesson:
            why += " What I learned: " + lesson
        why += (" " + motto if motto else "")
        hunter = key == "alpha" and engine.get("pick_side") in {"over", "under"}
        out[key] = {
            "persona": key,
            "name": (PERSONAS.get(key) or {}).get("name", key),
            "motto": (PERSONAS.get(key) or {}).get("motto"),
            "id": packet.get("id"),
            "player": packet.get("player"),
            "team": packet.get("team"),
            "game": packet.get("game"),
            "stat": packet.get("stat"),
            "line": packet.get("line"),
            "side": engine["pick_side"] if hunter else (
                (engine.get("stance") if engine.get("stance") in {"over", "yes"} else ("yes" if packet.get("stat") == "anytime_td" else "over"))
                if key == "nick_notes" else packet.get("chosen_side")
            ),
            "price": engine["pick_price"] if hunter and engine.get("pick_price") is not None else (
                (packet.get("over_price") if packet.get("over_price") is not None else packet.get("chosen_price"))
                if key == "nick_notes"
                else packet.get("chosen_price")
            ) or packet.get("chosen_price"),
            "book": packet.get("book"),
            "sim_mean": packet.get("sim_mean"),
            "sim_p": packet.get("sim_p_side"),
            "novig": packet.get("novig"),
            "p": engine["pick_p"] if hunter else engine.get("p"),
            "ev": engine.get("pick_ev") if hunter else (None if _ev_at(engine.get("p"), packet.get("chosen_price")) is None else round(_ev_at(engine.get("p"), packet.get("chosen_price")) / 100, 4)),
            "stance": engine["pick_side"] if hunter else engine.get("stance"),
            "forced": forced,
            "stake_cap": 0.03 if (forced or (key in {"nick_notes", "alpha"} and engine.get("small_stake"))) else None,
            **({"proj": (engine.get("proj") or {}).get("proj"), "l3": (engine.get("proj") or {}).get("l3"), "season_avg": (engine.get("proj") or {}).get("season"),
                "opp_defense": (engine.get("proj") or {}).get("def_label"), "alt": engine.get("alt"), "under_flag": engine.get("pick_side") == "under"} if hunter else {}),
            "why": why if key != "nick_notes" else ((engine.get("reason") or engine.get("note") or why) + (" Small stake only." if engine.get("small_stake") else "")),
        }
    return out


def consensus_why(card: dict) -> str:
    packet = card.get("packet") or {}
    decision = card.get("decision") or {}
    cons = card.get("consensus") or {}
    label = pick_label(packet, decision.get("side"))
    p = _pct(cons.get("p"))
    ev = _pct(decision.get("ev"))
    agree = decision.get("agree") or 0
    reasons = [f"{agree} of 4 bots agree and the weighted meeting ground is {p}%"]
    if ev is not None:
        reasons.append(f"that's {ev}% EV at {_price(decision.get('price'))}")
    ctx = context_clause(packet)
    if ctx:
        reasons.append(ctx)
    reasons += reasons_for(packet)[:2]
    if decision.get("verdict") == "BET":
        if decision.get("thin"):
            open_ = f"Nothing cleared every bar, so I picked {label} as the best thin play at {decision.get('stake')}u because "
        else:
            open_ = f"I picked {label} for {decision.get('stake')}u because "
        tail = ""
    else:
        open_ = f"I'm passing on {label} because "
        tail = f" It fails on: {', '.join(decision.get('reasons') or ['the bar'])}."
    return open_ + _join(reasons[:4]) + "." + tail + " " + risk_for(packet, cons.get("p"))


def leg_why(leg: dict, packet: dict | None = None) -> str:
    packet = packet or {}
    label = pick_label({**packet, **{"player": leg.get("player"), "stat": leg.get("stat"), "line": leg.get("line")}}, leg.get("side"))
    reasons = [f"the bots put it at {_pct(leg.get('consensus_p'))}% for {_pct(leg.get('consensus_ev'))}% EV at {_price(leg.get('price'))} ({leg.get('book')})"]
    ctx = context_clause(packet) if packet else None
    if ctx:
        reasons.append(ctx)
    reasons += reasons_for(packet)[:2] if packet else []
    return f"I picked {label} because " + _join(reasons[:3]) + "."


def parlay_why(ticket: dict) -> str:
    legs = ticket.get("legs") or []
    joint, indep = _pct(ticket.get("joint_p")), _pct(ticket.get("independent_p"))
    reasons = [f"the sim hits {'both' if len(legs) == 2 else 'all ' + str(len(legs))} legs together {joint}% of the time vs {indep}% if they were independent"]
    reasons.append(f"it pays {_price(ticket.get('payout_american'))} against a fair price of {_price(ticket.get('fair_american'))}")
    if ticket.get("ev") is not None:
        reasons.append(f"that's {_pct(ticket.get('ev'))}% EV per unit")
    if ticket.get("sgp"):
        reasons.append(f"it's a same-game parlay, so on the builder demand {_price(ticket.get('need_american'))} or better")
    ctxs = [f"{leg.get('player')}: {leg.get('ctx')}" for leg in legs if leg.get("ctx")]
    if ctxs:
        reasons.insert(2, "; ".join(ctxs[:2]))
    names = " + ".join(f"{leg.get('player')} {leg.get('side')} {leg.get('line')}" for leg in legs)
    risk = "Risk: one miss kills the ticket"
    if ticket.get("thin") or ticket.get("actuary_clears") is False:
        risk += ", and the Actuary's low band is a loser, so it's a small thin stake"
    return f"I built {names} because " + _join(reasons[:4]) + ". " + risk + ". No locks."


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if not items:
        return "the numbers on the card lean this way"
    if len(items) == 1:
        return items[0]
    return "; ".join(items[:-1]) + "; and " + items[-1]


_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def polish_ok(draft: str, polished: str) -> bool:
    """Every number in the polished text must already appear in the draft."""
    if not isinstance(polished, str) or not polished.strip() or len(polished) > 700:
        return False
    allowed = {float(x) for x in _NUM.findall(draft)}
    for raw in _NUM.findall(polished):
        if not any(abs(float(raw) - a) < 1e-6 for a in allowed):
            return False
    return True


def parlay_vote_why(key: str, engine: dict, ticket: dict) -> str:
    p = _pct(engine.get("p"))
    joint = _pct(ticket.get("joint_p"))
    price = _price(ticket.get("payout_american"))
    try:
        from hub.odds import implied_prob
        breakeven = round(implied_prob(int(ticket.get("payout_american"))) * 100, 1)
    except Exception:
        breakeven = None
    stance = "yes" if (engine.get("p") or 0) >= 0.53 else "pass"
    verb = "I vote yes on this parlay" if stance == "yes" else "I'm a pass on this parlay as a full bet"
    reasons = []
    if key == "professor":
        reasons.append(f"the joint sim hit rate is {joint}% and after shrinking it I hold {p}%")
    elif key == "alpha":
        reasons.append(f"it pays {price}, which only needs {breakeven}% to break even, and the sim says {joint}%")
    elif key == "actuary":
        lo = _pct(engine.get("lo"))
        reasons.append(f"my low band is {lo}%, and the EV there {'still clears' if engine.get('clears') else 'does not clear'} my floor")
    else:
        edge = _f(ticket.get("correlation_edge"), 4)
        if edge is not None:
            reasons.append(f"the legs move together: {joint}% joint vs {_pct(ticket.get('independent_p'))}% independent ({'+' if edge >= 0 else ''}{round(edge * 100, 1)} pts)")
    if ticket.get("ev") is not None:
        reasons.append(f"the ticket is {_pct(ticket.get('ev'))}% EV per unit")
    return f"{verb} because " + _join(reasons) + ". Risk: one leg misses and it's dead."
