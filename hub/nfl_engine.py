"""Matchup Monte Carlo shared with pwa/sim-engine.js.

Rates on the spec are already shrunk. This loop applies them the same way
the browser does: market-anchored scoring, lognormal yards, route x TPRR targets.
"""

from __future__ import annotations

import math

TD_BASE = 0.211
TD_EPA = 0.35
FG_RATE = 0.135
EXPLOSIVE_P = 0.08
EXPLOSIVE_MULT = 2.15
YARD_SIGMA = 0.55
YARD_MEAN_FIX = 1.0 + EXPLOSIVE_P * (EXPLOSIVE_MULT - 1.0)

from hub.v88 import V88, v88_td  # noqa: E402


def _rec_game_cap(player: dict) -> float:
    try:
        from hub.nfl_volume import volume_cap
        return float(volume_cap(player, "rec_yds"))
    except Exception:
        return 200.0


def _carry_game_cap(player: dict) -> float:
    try:
        from hub.nfl_volume import volume_cap
        return float(volume_cap(player, "rush_att"))
    except Exception:
        return 35.0


def simulate_matchup(spec: dict, n: int = 10000, seed: int = 1, legs: list[dict] | None = None, couple: bool = True, audit: bool = False, snap_volume: bool = True) -> dict:
    trials = max(1, int(n))
    rng = mulberry32(seed)
    env = environment(spec)
    away = prepare_side(spec.get("away") or {}, spec.get("home") or {}, spec, env, home=False)
    home = prepare_side(spec.get("home") or {}, spec.get("away") or {}, spec, env, home=True)
    sides = (away, home)
    score = [[0.0] * trials, [0.0] * trials]
    team_pass = [[0.0] * trials, [0.0] * trials]
    team_rush = [[0.0] * trials, [0.0] * trials]
    keys = ("att", "comp", "pyd", "ptd", "int", "car", "ryd", "rtd", "tgt", "rec", "cyd", "ctd")
    for side in sides:
        for player in side["players"]:
            player["box"] = {key: [0.0] * trials for key in keys}
    for t in range(trials):
        points = [0.0, 0.0]
        for drive in range(22):
            off_i = drive % 2
            off = sides[off_i]
            margin = points[off_i] - points[1 - off_i]
            script = _clamp(-margin, -14.0, 14.0) * 0.006
            if drive >= 11:
                script += _clamp(-margin, -14.0, 14.0) * 0.005
            script = _clamp(script, -0.10, 0.12)
            env_now = env["h2"] if drive >= 11 and env.get("h2") else (env.get("h1") or env)
            rate = off["pass_rate"] + script
            if env_now is not None and env.get("run_nudge") is not None and env_now.get("run_nudge") is not None:
                rate -= float(env_now["run_nudge"]) - float(env["run_nudge"])
            if drive >= 16 and margin > 8:
                rate -= 0.04
            rate = _clamp(rate, 0.42, 0.72)
            plays = max(4, _negbin(rng, off["plays"]))
            wet_extra = 0.006 * (float(env.get("fumble_mult") or 1.0) - 1.0)
            lost = False
            for _play in range(plays):
                if rng() < rate:
                    qb = off["qb"]
                    catchers = off["catchers"]
                    if qb is None or not catchers:
                        continue
                    if rng() < off["sack"]:
                        continue
                    qb["box"]["att"][t] += 1.0
                    if rng() < float(off.get("throwaway") or 0.0):
                        continue
                    catch_pool = catchers
                    if drive >= 11 and margin < 0 and catchers:
                        boost = 1.0 + _clamp(-margin, 0.0, 14.0) / 14.0 * 0.20
                        if boost > 1.01:
                            catch_pool = []
                            for catcher in catchers:
                                row = dict(catcher)
                                if catcher.get("pos") == "RB":
                                    row["_weight"] = float(catcher.get("_weight") or 0.0) * boost
                                catch_pool.append(row)
                    target_row = _pick(rng, catch_pool, "_weight")
                    target = next(c for c in catchers if c.get("name") == target_row.get("name") and c.get("pos") == target_row.get("pos"))
                    target["box"]["tgt"][t] += 1.0
                    complete_p = _clamp(qb["_comp"] * (0.82 + 0.18 * target["_open"]), 0.52, 0.71)
                    if rng() < complete_p:
                        qb["box"]["comp"][t] += 1.0
                        target["box"]["rec"][t] += 1.0
                        floor = 0.25 if target.get("pos") == "RB" else 0.88
                        rel = _clamp(float(target.get("_ypr") or 11.0) / 11.0, floor, 1.18)
                        ypa_scale = (
                            float(env_now.get("pass_boost") or 1.0) / float(env.get("pass_boost") or 1.0)
                            if env_now and env.get("pass_boost")
                            else 1.0
                        )
                        yards = _lognorm(rng, max(4.0, qb["_ypa_abs"] * ypa_scale / max(qb["_comp"], 0.55) * rel * 1.07))
                        yards = min(yards, max(0.0, _rec_game_cap(target) - target["box"]["cyd"][t]))
                        qb["box"]["pyd"][t] += yards
                        target["box"]["cyd"][t] += yards
                        team_pass[off_i][t] += yards
                        if wet_extra > 0 and rng() < wet_extra:
                            lost = True
                            break
                    elif rng() < _clamp(qb["_int"] / max(0.25, 1.0 - qb["_comp"]), 0.02, 0.12):
                        qb["box"]["int"][t] += 1.0
                else:
                    rushers = off["rushers"]
                    if not rushers:
                        continue
                    rusher = _pick(rng, rushers, "_carry")
                    if rusher["box"]["car"][t] >= _carry_game_cap(rusher):
                        continue
                    rusher["box"]["car"][t] += 1.0
                    yards = _lognorm(rng, max(2.5, rusher["_ypc"]))
                    rusher["box"]["ryd"][t] += yards
                    team_rush[off_i][t] += yards
                    if wet_extra > 0 and rng() < wet_extra:
                        lost = True
                        break
            if lost:
                continue
            if rng() < off["p_td"]:
                points[off_i] += 7.0
                if rng() < rate and off["qb"] is not None and off["catchers"]:
                    off["qb"]["box"]["ptd"][t] += 1.0
                    _pick(rng, off["catchers"], "_weight")["box"]["ctd"][t] += 1.0
                elif off["rushers"]:
                    _pick(rng, off["rushers"], "_carry")["box"]["rtd"][t] += 1.0
            elif rng() < off["p_fg"]:
                points[off_i] += 3.0
        score[0][t] = points[0]
        score[1][t] = points[1]
    for index, side in enumerate(sides):
        _add_gadget_carries(side["players"], rng, trials)
        _shrink_touchdowns(side["players"], rng)
        hs = spec.get("homeSpread")
        if hs is None:
            hs = spec.get("home_spread")
        # sides are (away, home). A negative home spread means the home team is favored.
        favored = None if hs is None else ((-float(hs)) if index == 1 else float(hs))
        _redraw_markets(
            side, rng, trials, team_pass[index],
            own_score=score[index], opp_score=score[1 - index],
            favored_by=favored, total=spec.get("total"), snap_volume=snap_volume,
        )
    if couple:
        _couple_game(away, home, score[0], score[1], rng)
        for index, side in enumerate(sides):
            qb = side.get("qb")
            if qb is not None:
                team_pass[index][:] = qb["box"]["pyd"]
    rush_avg = (float(away.get("weather_rush_add") or 0.0) + float(home.get("weather_rush_add") or 0.0)) / 2.0
    env["weather_adj"] = format_weather_adj(env, rush_avg)
    packed = {
        "n": trials,
        "away": _pack(away, score[0], team_pass[0], team_rush[0]),
        "home": _pack(home, score[1], team_pass[1], team_rush[1]),
        "homeWin": sum(1 for t in range(trials) if score[1][t] > score[0][t]) / trials,
        "total": _mean([score[0][t] + score[1][t] for t in range(trials)]),
        "weather_adj": env.get("weather_adj") or "",
        "guard_log": list(away.get("guard_log") or []) + list(home.get("guard_log") or []),
    }
    if legs:
        away["team"] = (spec.get("away") or {}).get("team")
        home["team"] = (spec.get("home") or {}).get("team")
        hits, values = _leg_hits(away, home, legs, trials)
        packed["hits"] = hits
        packed["values"] = values
    if audit:
        packed["corr"] = _measured_corr(away, home, score[0], score[1])
    return packed


def _wx_num(*values) -> float:
    for value in values:
        if value is None or value is False:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def _wx_object(spec: dict) -> dict:
    raw = (spec or {}).get("weather")
    return raw if isinstance(raw, dict) else {}


def _hours_slice(hours, start_frac: float, end_frac: float) -> dict | None:
    if not hours:
        return None
    start = int(start_frac * len(hours))
    end = max(start + 1, int(__import__("math").ceil(end_frac * len(hours))))
    slice_ = hours[start:end]
    if not slice_:
        return None

    def avg(key: str) -> float:
        return sum(float(row.get(key) or 0.0) for row in slice_) / len(slice_)

    def mx(key: str) -> float:
        return max(float(row.get(key) or 0.0) for row in slice_)

    return {
        "wind": avg("wind_mph"),
        "gust": mx("gust_mph"),
        "precip": avg("precip_probability") or avg("precip"),
        "precipIn": avg("precip_in"),
    }


def _read_weather_half(spec: dict, which: str) -> dict:
    wx = _wx_object(spec)
    hours = wx.get("hours") or spec.get("hours") or []
    early = _hours_slice(hours, 0.0, 0.5)
    late = _hours_slice(hours, 0.5, 1.0)
    wind = _wx_num(spec.get("wind_mph"), wx.get("wind_mph"), spec.get("wind_game"), wx.get("wind_game_mph"), spec.get("wind"))
    gust = _wx_num(spec.get("gust_mph"), wx.get("gust_mph"), spec.get("gust"))
    if which == "h1" and early and early.get("gust"):
        gust = early["gust"]
    precip = _wx_num(spec.get("precip"), wx.get("precip_probability"), wx.get("precip"))
    precip_in = _wx_num(spec.get("precip_in"), wx.get("precip_in"))
    wet = bool(spec.get("wet") or wx.get("wet"))
    if which == "h2":
        wind = _wx_num(spec.get("wind_late_mph"), wx.get("wind_late_mph"), wind)
        gust = _wx_num(spec.get("gust_late_mph"), wx.get("gust_late_mph"), gust)
        if late and (late.get("precipIn") or late.get("precip")):
            precip_in = late["precipIn"]
            if late.get("precip"):
                precip = late["precip"]
    return {"wind": wind, "gust": gust, "precip": precip, "precipIn": precip_in, "wet": wet}


def _weather_factors(half: dict, altitude: float, snow: bool) -> dict:
    sus = max(0.0, float(half.get("wind") or 0.0))
    gust = max(0.0, float(half.get("gust") or 0.0))
    eff = sus + 0.40 * min(gust - sus, 20.0) if gust > sus else sus
    prob = float(half.get("precip") or 0.0)
    if prob > 1:
        prob = prob / 100.0
    prob = max(0.0, min(1.0, prob))
    precip_in = max(0.0, float(half.get("precipIn") or 0.0))
    wet = bool(half.get("wet") or precip_in >= 0.02 or prob >= 0.50)

    wind_cut = 0.0
    if eff >= 12:
        wind_cut = min(0.10, 0.005 * (eff - 12) + (0.02 if eff >= 15 else 0.0))
    rain_cut = 0.0
    if precip_in >= 0.015 or wet or prob >= 0.40:
        intensity = min(1.0, precip_in / 0.18)
        rain_cut = (0.02 + 0.06 * intensity) * max(prob, 0.70 if wet and precip_in >= 0.05 else prob)
    if snow:
        rain_cut += 0.04
    rain_cut = min(0.12, rain_cut)
    pass_cut = min(0.16, max(0.0, 1.0 - (1.0 - wind_cut) * (1.0 - rain_cut)))
    att_m = 1.0 - min(0.12, 0.55 * pass_cut + (0.025 if (eff >= 18 or gust >= 25) else 0.0) + (0.015 if rain_cut >= 0.05 else 0.0))
    ypa_m = 1.0 - min(0.08, 0.40 * pass_cut)
    boost = ypa_m
    if altitude >= 3000:
        boost *= 1.0 + min(0.03, 0.01 * (altitude - 3000) / 1000.0)
    comp_pen = min(0.05, max(0.0, 0.003 * max(0.0, eff - 12) + 0.03 * rain_cut / 0.08))
    fg_pen = min(0.28, ((0.01 * (eff - 12)) if eff >= 12 else 0.0) + (0.04 if gust >= 22 else 0.0) + (0.03 if gust >= 30 else 0.0) + rain_cut * 0.6)
    run_nudge = max(0.0, 1.0 - att_m)
    pace_m = 1.0 - min(0.025, pass_cut * 0.15)
    fumble_mult = 1.25 if (wet or precip_in >= 0.02 or prob >= 0.50) else 1.0
    return {
        "wind": round(eff, 2),
        "gust": gust,
        "pass_boost": round(boost, 4),
        "att_m": round(att_m, 4),
        "pace_m": round(pace_m, 4),
        "pass_yds_m": round(att_m * boost, 4),
        "comp_pen": round(comp_pen, 4),
        "fg_pen": round(fg_pen, 4),
        "run_nudge": round(run_nudge, 4),
        "fumble_mult": fumble_mult,
        "pass_cut": round(pass_cut, 4),
    }


def _mix_weather_halves(first: dict, second: dict) -> dict:
    keys = ("wind", "gust", "pass_boost", "att_m", "pace_m", "pass_yds_m", "comp_pen", "fg_pen", "run_nudge", "fumble_mult", "pass_cut")
    return {key: (float(first.get(key) or 0.0) + float(second.get(key) or 0.0)) / 2.0 for key in keys}


def format_weather_adj(env: dict, rush_add: float) -> str:
    if not env or env.get("indoor") or not env.get("applied"):
        return ""
    cut = round((1.0 - float(env.get("pass_yds_m") or env.get("pass_boost") or 1.0)) * 100)
    rush = float(rush_add or 0.0)
    if cut < 2 and abs(rush) < 0.4:
        return ""
    rush_txt = f"+{round(rush, 1)}" if rush >= 0 else str(round(rush, 1))
    return f"Weather adj: pass −{cut}%, rush {rush_txt} carries"


def environment(spec: dict) -> dict:
    roof = str((spec or {}).get("roof") or "")
    indoor = any(token in roof.lower() for token in ("indoor", "dome", "canopy", "closed", "retractable"))
    wx = _wx_object(spec)
    altitude = 0.0 if indoor else _wx_num((spec or {}).get("altitude"), wx.get("altitude"))
    snow = (not indoor) and bool(
        (spec or {}).get("snow")
        or wx.get("snow")
        or ("snow" in str((spec or {}).get("wx") or wx.get("precip_type") or (spec or {}).get("precip_type") or "").lower())
    )
    if indoor:
        boost = 1.025
        if altitude >= 3000:
            boost *= 1.0 + min(0.03, 0.01 * (altitude - 3000) / 1000.0)
        return {
            "indoor": True,
            "wind": 0.0,
            "gust": 0.0,
            "pass_boost": boost,
            "att_m": 1.0,
            "pace_m": 1.0,
            "pass_yds_m": boost,
            "comp_pen": 0.0,
            "fg_pen": 0.0,
            "run_nudge": 0.0,
            "fumble_mult": 1.0,
            "applied": False,
            "weather_adj": "",
            "h1": None,
            "h2": None,
        }
    h1 = _weather_factors(_read_weather_half(spec, "h1"), altitude, snow)
    h2 = _weather_factors(_read_weather_half(spec, "h2"), altitude, snow)
    mixed = _mix_weather_halves(h1, h2)
    mixed.update({
        "indoor": False,
        "h1": h1,
        "h2": h2,
        "applied": mixed["pass_yds_m"] < 0.985 or mixed["att_m"] < 0.99,
        "weather_adj": "",
    })
    return mixed


def _is_out(player: dict) -> bool:
    status = str(player.get("status") or "").lower()
    return bool(player.get("out")) or status in {"out", "ir", "doubtful", "inactive", "suspended"} or "reserve" in status


def _coverage_mults(opp: dict, league_cov: float) -> tuple[float, float]:
    corners = [player for player in (opp.get("cb") or []) if not _is_out(player) and player.get("cov") is not None]
    corners.sort(key=lambda player: player.get("depth") if player.get("depth") is not None else 99)

    def mult(grade):
        if grade is None:
            return 1.0
        return _clamp(1.0 - (float(grade) - league_cov) / 400.0, 0.93, 1.07)

    if not corners:
        return 1.0, 1.0
    outside = sum(float(player["cov"]) for player in corners[:2]) / min(2, len(corners))
    nickel = float(corners[2]["cov"]) if len(corners) > 2 else outside
    return mult(outside), mult(nickel)


def _slot_heavy(player: dict) -> bool:
    if player.get("role") == "Slot":
        return True
    slot = player.get("slot_rate")
    adot = player.get("adot")
    return slot is not None and float(slot) >= 0.28 and (adot is None or float(adot) < 9.0)


def _shrink(sample, prior: float = 80.0) -> float:
    try:
        size = float(sample or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if size <= 0:
        return 0.0
    return size / (size + prior)


def _rush_cut(opp: dict) -> float:
    """Each missing starting pass rusher trims the blitz and pressure rates."""
    front = sorted(opp.get("dl") or [], key=lambda player: player.get("depth") if player.get("depth") is not None else 99)
    gone = sum(1 for player in front[:4] if _is_out(player))
    return min(0.18, 0.06 * gone)


def _safety_bump(opp: dict) -> float:
    """Replaced by injury_impact, which uses roster pos and a starter/star weight."""
    return 1.0


def _injury_name_key(name: str) -> str:
    import re
    import unicodedata
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _injury_roster_pos(player: dict, side: dict) -> str:
    pos = str(player.get("pos") or player.get("group") or player.get("group_name") or "").upper()
    if pos:
        return pos
    want = _injury_name_key(player.get("name") or "")
    for row in side.get("roster") or []:
        if _injury_name_key(row.get("name") or "") == want:
            return str(row.get("pos") or row.get("group") or "").upper()
    return ""


def _injury_role(player: dict, side: dict, source: str) -> str:
    pos = _injury_roster_pos(player, side)
    if pos in {"S", "SS", "FS", "SAF"}:
        return "S"
    if pos in {"CB", "DB", "NB", "NCB"}:
        return "CB"
    if pos in {"LT", "LG", "C", "RG", "RT", "OT", "OG", "G", "T", "OL", "IOL"}:
        return "OL"
    if pos in {"DE", "DT", "NT", "EDGE", "DL", "IDL", "LE", "RE"}:
        return "DL"
    if pos in {"LB", "ILB", "OLB", "MLB"}:
        return "LB"
    return {"cb": "CB", "dl": "DL", "ol": "OL", "s": "S", "lb": "LB"}.get(source)


def _injury_status_weight(player: dict) -> float:
    status = str((player or {}).get("status") or "").lower()
    if (player or {}).get("out") or status in {"out", "ir", "doubtful", "inactive", "suspended"} or "reserve" in status:
        return 1.0
    if status in {"q", "questionable", "gtd", "day-to-day"} or "game time" in status:
        return 0.45
    return 0.0


def _injury_starter_weight(player: dict) -> float:
    snap = player.get("snap_share")
    if snap is None:
        snap = player.get("snap")
    try:
        snap = None if snap is None else float(snap)
    except (TypeError, ValueError):
        snap = None
    if snap is not None and snap > 0:
        return _clamp(snap / 100.0 if snap > 1 else snap, 0.1, 1.0)
    try:
        ovr = float(player.get("overall") or 0)
    except (TypeError, ValueError):
        ovr = 0.0
    if ovr >= 88:
        return 1.0
    if ovr >= 80:
        return 0.75
    if ovr >= 75:
        return 0.45
    depth = 9 if player.get("depth") is None else int(player.get("depth") or 9)
    if depth <= 1:
        return 0.7
    if depth == 2:
        return 0.4
    return 0.2


def _injury_star_boost(player: dict, role: str) -> float:
    try:
        ovr = float(player.get("overall") or 0)
    except (TypeError, ValueError):
        ovr = 0.0
    if ovr >= 92:
        return 1.4
    if ovr >= 86:
        return 1.2
    if role == "S" and ovr >= 88:
        return 1.35
    return 1.0


def _collect_injury_unit(side: dict) -> list[dict]:
    rows: list[dict] = []
    seen: dict[str, dict] = {}

    def add(player: dict, source: str) -> None:
        if not player or not player.get("name"):
            return
        key = _injury_name_key(player["name"])
        if key in seen:
            if not seen[key].get("pos") and player.get("pos"):
                seen[key]["pos"] = player.get("pos")
            if not seen[key].get("overall") and player.get("overall"):
                seen[key]["overall"] = player.get("overall")
            return
        row = {
            "name": player["name"],
            "pos": player.get("pos"),
            "group": player.get("group") or player.get("group_name"),
            "status": player.get("status"),
            "depth": player.get("depth"),
            "overall": player.get("overall") or 0,
            "snap": player.get("snap"),
            "snap_share": player.get("snap_share"),
            "source": source,
            "out": player.get("out"),
        }
        row["role"] = _injury_role(row, side, source)
        if not row["role"]:
            return
        seen[key] = row
        rows.append(row)

    for key in ("ol", "dl", "cb", "lb", "s"):
        for player in side.get(key) or []:
            add(player, key)
    for player in side.get("roster") or []:
        add(player, player.get("group") or "roster")
    return rows


def injury_impact(side: dict, opp: dict) -> dict:
    empty = {"passEff": 1.0, "passComp": 1.0, "passSuccess": 1.0, "passExpl": 1.0, "rushYpc": 1.0, "sack": 1.0, "lines": [], "absences": []}
    try:
        scale = {"CB": 0.025, "S": 0.035, "LB": 0.02, "DL": 0.03, "OL": 0.03}

        def weigh(unit_side: dict, role: str) -> dict:
            hits = []
            raw = 0.0
            for row in _collect_injury_unit(unit_side):
                if row.get("role") != role:
                    continue
                gone = _injury_status_weight(row)
                if gone <= 0:
                    continue
                weight = gone * _injury_starter_weight(row) * _injury_star_boost(row, role)
                if weight < 0.12:
                    continue
                raw += weight
                try:
                    ovr = float(row.get("overall") or 0)
                except (TypeError, ValueError):
                    ovr = 0.0
                hits.append({"name": row["name"], "role": role, "weight": weight, "status": row.get("status"), "overall": ovr})
            hits.sort(key=lambda row: row["weight"], reverse=True)
            return {"raw": raw, "hits": hits, "pts": raw * scale.get(role, 0.025)}

        cb = weigh(opp, "CB")
        saf = weigh(opp, "S")
        lb = weigh(opp, "LB")
        dl = weigh(opp, "DL")
        ol = weigh(side, "OL")
        pass_pts = _clamp(cb["pts"] + saf["pts"], -0.12, 0.12)
        rush_pts = _clamp(dl["pts"] + lb["pts"] - 0.6 * ol["pts"], -0.12, 0.12)
        sack_pts = _clamp(ol["pts"] - dl["pts"], -0.12, 0.12)

        def line_for(team: str, label: str, hits: list, text: str) -> str | None:
            names = [row for row in hits if row["weight"] >= 0.25 or row["overall"] >= 75][:4]
            if not names:
                return None
            import re
            who = ", ".join(row["role"] + " " + re.sub(r"\s+Jr\.?$", " Jr", row["name"]) for row in names)
            verb = "Q" if all(str(row.get("status") or "").lower().startswith("q") for row in names) else "out"
            return f"{team} {label}: {who} {verb}, {text}"

        team = (opp or {}).get("team") or "Opp"
        own = (side or {}).get("team") or "Offense"
        lines = []
        sec_hits = sorted(saf["hits"] + cb["hits"], key=lambda row: row["weight"], reverse=True)
        if abs(pass_pts) >= 0.015:
            line = line_for(team, "secondary", sec_hits, f"opp pass eff {pass_pts:+.0%}")
            if line:
                lines.append(line)
        front_hits = sorted(dl["hits"] + lb["hits"], key=lambda row: row["weight"], reverse=True)
        if abs(rush_pts) >= 0.015 and (dl["raw"] + lb["raw"]) >= 0.4:
            line = line_for(team, "front seven", front_hits, f"opp rush YPC {rush_pts:+.0%}")
            if line:
                lines.append(line)
        if abs(sack_pts) >= 0.015 and ol["raw"] >= 0.4:
            line = line_for(own, "OL", ol["hits"], f"sack rate {sack_pts:+.0%}")
            if line:
                lines.append(line)
        return {
            "passEff": 1.0 + pass_pts,
            "passComp": 1.0 + 0.4 * pass_pts,
            "passSuccess": 1.0 + 0.7 * pass_pts,
            "passExpl": 1.0 + 0.6 * pass_pts,
            "rushYpc": 1.0 + rush_pts,
            "sack": 1.0 + sack_pts,
            "lines": lines,
            "absences": sec_hits + front_hits + ol["hits"],
        }
    except Exception:
        return empty


def apply_injury_impact(live: list, qb: dict | None, inj: dict, sack: float) -> float:
    if not inj:
        return sack
    if qb is not None:
        if qb.get("_ypa_abs"):
            qb["_ypa_abs"] = _clamp(float(qb["_ypa_abs"]) * inj["passEff"], 5.2, 8.0)
        if qb.get("_comp"):
            qb["_comp"] = _clamp(float(qb["_comp"]) * inj["passComp"], 0.54, 0.72)
        if qb.get("_cal_pyd") is not None:
            qb["_cal_pyd"] = float(qb["_cal_pyd"]) * inj["passEff"]
    for player in live or []:
        if player.get("_ypc"):
            player["_ypc"] = _clamp(float(player["_ypc"]) * inj["rushYpc"], 2.4, 6.8)
        if player.get("_open"):
            player["_open"] = _clamp(float(player["_open"]) * inj["passSuccess"], 0.8, 1.28)
        if player.get("_ypr") and player.get("pos") in {"WR", "TE"}:
            player["_ypr"] = _clamp(float(player["_ypr"]) * inj["passExpl"], 7.5, 16.0)
        if player.get("_cal_yds") is not None and player.get("pos") in {"WR", "TE"}:
            player["_cal_yds"] = float(player["_cal_yds"]) * inj["passEff"]
    return sack * float(inj.get("sack") or 1.0)


def _is_out_row(row: dict) -> bool:
    return str(row.get("status") or "").lower() in {"out", "ir", "injured reserve"} or row.get("forcedOut")


def _rusher_press_sum(opp: dict) -> float | None:
    seen = set()
    rows = []
    for bag in (opp.get("players"), opp.get("dl"), opp.get("lb"), opp.get("roster")):
        for row in bag or []:
            if not isinstance(row, dict) or not row.get("name") or _is_out_row(row) or row["name"] in seen:
                continue
            unit = row.get("unit") if isinstance(row.get("unit"), dict) else {}
            if unit.get("press_rate") is None:
                continue
            pos = str(row.get("pos") or row.get("position") or row.get("group") or "").upper().replace("-", "").replace(" ", "")
            if pos not in {"DE", "DT", "NT", "OLB", "LOLB", "ROLB", "EDGE", "LDE", "RDE", "DL", "IDL", "LB"} and unit.get("press_pg") is None:
                continue
            seen.add(row["name"])
            rows.append((unit.get("press_rate"), row.get("depth") if row.get("depth") is not None else 99, unit.get("g") or 0))
    rows.sort(key=lambda item: (item[1], -item[2], -item[0]))
    used = [r for i, r in enumerate(rows) if r[1] <= 2 or i < 5][:5]
    if not used:
        return None
    return sum(r[0] for r in used)


def _matchup_pressure_rate(side: dict, opp: dict, league: dict) -> float | None:
    cut = _rush_cut(opp)
    team_rate = None if opp.get("pressure_rate") is None else float(opp["pressure_rate"])
    rusher_sum = _rusher_press_sum(opp)
    rate = team_rate
    if team_rate is not None and rusher_sum is not None:
        rate = 0.55 * team_rate + 0.45 * _clamp(rusher_sum, 0.04, 0.50)
    elif rusher_sum is not None:
        rate = _clamp(rusher_sum, 0.04, 0.50)
    if rate is None:
        return None
    ol = (side or {}).get("unit_ol") or {}
    allow = ol.get("press_allow")
    lg_allow = league.get("press_allow")
    if lg_allow is None and isinstance(league.get("unit"), dict):
        lg_allow = league["unit"].get("press_allow")
    if allow is not None and lg_allow:
        rate *= _clamp(1 + 0.25 * (float(allow) - float(lg_allow)) / 0.08, 0.94, 1.06)
    pbwr = ol.get("pbwr")
    lg_pbwr = league.get("pbwr")
    if pbwr is not None and lg_pbwr:
        # Higher pass-block win rate trims pressure. Modest, capped.
        rate *= _clamp(1 - 0.30 * _clamp((float(pbwr) - float(lg_pbwr)) / 0.08, -1, 1), 0.90, 1.10)
    return rate * (1.0 - cut)



def _recency_mult(player: dict, kind: str) -> float:
    """Last-3-week share vs season, modest usage tilt. 1.0 when sample is thin."""
    trend = player.get("trend") or {}
    blob = trend.get(kind) or {}
    l3, szn = blob.get("l3"), blob.get("szn")
    games = trend.get("games") or 0
    if l3 is None or not szn or games < 2:
        # fall back to raw shares if the packed trend missed
        l3 = player.get("tgt_share_l3" if kind == "tgt" else "car_share_l3")
        szn = player.get("tgt_share_szn" if kind == "tgt" else "car_share_szn")
        games = player.get("trend_games_l3") or games
    if l3 is None or not szn or (games or 0) < 2:
        return 1.0
    return _clamp(1.0 + 0.35 * _clamp(float(l3) / float(szn) - 1.0, -0.40, 0.50), 0.85, 1.18)


def _zone_td_mult(player: dict, kind: str) -> float:
    """Anytime TD lift when RZ/GL share exceeds regular usage share."""
    rz = player.get("rz_tgt_share" if kind == "tgt" else "rz_car_share")
    gl = player.get("gl_tgt_share" if kind == "tgt" else "gl_car_share")
    vol = player.get("tgt_share_szn" if kind == "tgt" else "car_share_szn")
    if vol is None:
        vol = (player.get("trend") or {}).get(kind, {}).get("szn")
    if rz is None and gl is None:
        return 1.0
    vol = float(vol or 0.0)
    lift = 1.0
    if rz is not None:
        lift += 0.25 * (float(rz) - vol)
    if gl is not None:
        lift += 0.20 * (float(gl) - vol)
    return _clamp(lift, 0.80, 1.35)


def _qb_coverage(qb: dict | None, opp: dict, league: dict, side: dict | None = None) -> float:
    """Return the sack-rate add from blitz and pressure. Also nudges the quarterback's comp, YPA, and INT rate."""
    if qb is None:
        return 0.0
    comp_adj = 0.0
    ypa_adj = 0.0
    sack_adj = 0.0
    int_adj = 0.0
    cut = _rush_cut(opp)
    blitz = None if opp.get("blitz_rate") is None else float(opp["blitz_rate"]) * (1.0 - cut)
    league_blitz = league.get("blitz")
    if blitz is not None and league_blitz is not None and qb.get("qb_blitz_comp") is not None and qb.get("qb_base_comp") is not None:
        extra = _clamp(float(blitz) - float(league_blitz), -0.10, 0.10)
        scale = _shrink(qb.get("qb_blitz_n")) * (extra / 0.10 if extra else 0.0) * float(league.get("w_blitz", 1.0))
        comp_adj += scale * (float(qb["qb_blitz_comp"]) - float(qb["qb_base_comp"]))
        if qb.get("qb_blitz_ypa") is not None and qb.get("qb_base_ypa") is not None:
            ypa_adj += scale * (float(qb["qb_blitz_ypa"]) - float(qb["qb_base_ypa"]))
        if qb.get("qb_blitz_sack") is not None and qb.get("qb_base_sack") is not None:
            sack_adj += scale * (float(qb["qb_blitz_sack"]) - float(qb["qb_base_sack"]))
        if qb.get("qb_blitz_int") is not None and qb.get("qb_base_int") is not None:
            int_adj += scale * (float(qb["qb_blitz_int"]) - float(qb["qb_base_int"]))
    pressure = _matchup_pressure_rate(side or {}, opp, league)
    league_pressure = league.get("pressure")
    qb["_scr_add"] = 0.0
    if pressure is not None and league_pressure is not None:
        # Pressure matchup: the extra pressure share this defense creates, times how much this
        # quarterback's comp, YPA, sack and scramble rates change when pressured vs clean.
        extra = _clamp(float(pressure) - float(league_pressure), -0.10, 0.10) * _shrink(opp.get("pressure_n"), 150.0)
        extra *= float(league.get("w_press", 1.0))
        ttt = qb.get("time_to_throw")
        lg_ttt = league.get("time_to_throw")
        if ttt is not None and lg_ttt:
            # Quick release damps the pressure effect; a long-holding QB slightly amplifies it.
            damp = _clamp(1.0 - 0.45 * _clamp((float(lg_ttt) - float(ttt)) / 0.40, -0.5, 1.0), 0.70, 1.15)
            extra *= damp
            qb["_ttt_damp"] = round(damp, 3)
        lp = league.get("press") or {}
        lc = league.get("clean") or {}

        qb_weight = float(league.get("w_press_qb", 1.0))
        part_weight = league.get("w_press_parts") or {}

        def gap(stat: str):
            base = None if lp.get(stat) is None or lc.get(stat) is None else float(lp[stat]) - float(lc[stat])
            hi = qb.get(f"qb_press_{stat}")
            lo = qb.get(f"qb_clean_{stat}")
            own = None if hi is None or lo is None else float(hi) - float(lo)
            if own is None:
                value = base
            elif base is None:
                value = own
            else:
                value = qb_weight * own + (1.0 - qb_weight) * base
            return None if value is None else value * float(part_weight.get(stat, 1.0))

        if extra:
            parts = {stat: gap(stat) for stat in ("comp", "ypa", "sack", "scr", "int")}
            if parts["comp"] is not None:
                comp_adj += _clamp(extra * parts["comp"], -0.02, 0.02)
            if parts["ypa"] is not None:
                ypa_adj += _clamp(extra * parts["ypa"], -0.30, 0.30)
            if parts["sack"] is not None:
                sack_adj += _clamp(extra * parts["sack"], -0.012, 0.012)
            if parts["int"] is not None:
                int_adj += _clamp(extra * parts["int"], -0.003, 0.003)
            if parts["scr"] is not None:
                qb["_scr_add"] = _clamp(extra * parts["scr"], -0.02, 0.02)
    man = opp.get("man_rate")
    league_man = league.get("man")
    if man is not None and league_man is not None and qb.get("qb_man_ypa") is not None and qb.get("qb_zone_ypa") is not None:
        extra = _clamp(float(man) - float(league_man), -0.15, 0.15)
        ypa_adj += _shrink(qb.get("qb_man_n")) * (extra / 0.15 if extra else 0.0) * (float(qb["qb_man_ypa"]) - float(qb["qb_zone_ypa"])) * 0.5
    qb["_comp"] = _clamp(float(qb.get("_comp") or 0.62) + _clamp(comp_adj, -0.025, 0.025), 0.54, 0.70)
    qb["_ypa_abs"] = _clamp(float(qb.get("_ypa_abs") or 6.4) + _clamp(ypa_adj, -0.35, 0.35), 5.3, 7.7)
    qb["_int"] = _clamp(float(qb.get("_int") or 0.022) + _clamp(int_adj, -0.004, 0.004), 0.012, 0.045)
    air, lg_air = qb.get("ngs_air_yards"), league.get("ngs_air_yards")
    if air is not None and lg_air:
        qb["_ypa_abs"] = _clamp(qb["_ypa_abs"] * _clamp(1 + 0.05 * _clamp((float(air) - float(lg_air)) / 2.0, -1, 1), 0.94, 1.08), 5.3, 7.9)
    aggr, lg_aggr = qb.get("ngs_aggr"), league.get("ngs_aggr")
    if aggr is not None and lg_aggr:
        qb["_int"] = _clamp(qb["_int"] * _clamp(1 + 0.10 * _clamp((float(aggr) - float(lg_aggr)) / 0.10, -1, 1), 0.90, 1.12), 0.012, 0.048)
    return _clamp(sack_adj, -0.015, 0.015)


def _tilt_man_zone(players: list[dict], opp: dict, league: dict) -> None:
    man = opp.get("man_rate")
    league_man = league.get("man")
    if man is None or league_man is None:
        return
    extra = _clamp(float(man) - float(league_man), -0.15, 0.15)
    if extra == 0:
        return
    for player in players:
        if player.get("pos") not in {"WR", "TE"} or player.get("status") == "out":
            continue
        if player.get("man_ypt") is None or player.get("zone_ypt") is None:
            continue
        shrink = _shrink(player.get("split_n"), 40.0)
        zone = max(float(player["zone_ypt"]), 6.0)
        edge = (float(player["man_ypt"]) - float(player["zone_ypt"])) / zone
        tilt = shrink * (extra / 0.15) * edge
        player["_weight"] = float(player.get("_weight") or 0.0) * _clamp(1.0 + 0.22 * tilt, 0.94, 1.06)
        player["_ypr"] = _clamp(float(player.get("_ypr") or 11.0) * _clamp(1.0 + 0.18 * tilt, 0.96, 1.04), 8.0, 14.5)


def prepare_side(side: dict, opp: dict, spec: dict, env: dict, *, home: bool) -> dict:
    league = spec.get("league") or {}
    players = [_copy_player(player) for player in side.get("players") or []]
    _concentrate(players)
    ol_pb = _unit(side.get("ol") or [], "pb", 5, side.get("madden_ol_pb"))
    ol_rb = _unit(side.get("ol") or [], "rb", 5, side.get("madden_ol_rb"))
    dl_pr = _unit(opp.get("dl") or [], "pr", 4, opp.get("madden_dl_pr"))
    run_def = _unit(opp.get("dl") or [], "run", 4, opp.get("madden_run_def"))
    cov = _unit(opp.get("cb") or [], "cov", 3, opp.get("madden_cov"))
    league_cov = float(league.get("cov") or cov or 0.0)
    pass_gap = 0.0 if ol_pb is None or dl_pr is None else float(ol_pb) - float(dl_pr)
    run_gap = 0.0 if ol_rb is None or run_def is None else float(ol_rb) - float(run_def)
    pass_trench = _clamp(1.0 + pass_gap / 350.0, 0.90, 1.10)
    run_trench = _clamp(1.0 + run_gap / 350.0, 0.90, 1.10)
    outside_mult, nickel_mult = _coverage_mults(opp, league_cov)
    safety = _safety_bump(opp)
    outside_mult *= safety
    nickel_mult *= safety
    cov_mult = 1.0 if cov is None else _clamp(1.0 - (cov - league_cov) / 400.0, 0.93, 1.07)
    lb_grade = _unit(opp.get("lb") or [], "cov", 3, None)
    lb_mult = cov_mult if lb_grade is None else _clamp(1.0 - (lb_grade - league_cov) / 400.0, 0.93, 1.07)
    removed = {row.get("name") for row in side.get("removed") or []}
    qbs = sorted([player for player in players if player["pos"] == "QB"], key=lambda player: player["depth"])
    wrs = sorted([player for player in players if player["pos"] == "WR"], key=lambda player: player["depth"])
    rbs = sorted([player for player in players if player["pos"] == "RB"], key=lambda player: player["depth"])
    starter = qbs[0] if qbs else None
    active_qb = next((player for player in qbs if player["status"] != "out"), None)

    def toggled(player: dict | None) -> bool:
        if player is None:
            return False
        if player.get("forcedOut"):
            return True
        return player.get("status") == "out" and player.get("name") not in removed

    drop = 0.0
    if toggled(starter):
        starter_ovr = float((starter or {}).get("madden_skill") or 78.0)
        backup_ovr = float((active_qb or starter or {}).get("madden_skill") or 66.0)
        drop += _clamp(5.0 + max(0.0, starter_ovr - backup_ovr) * 0.05, 5.0, 6.5)
        active_qb = None
    elif active_qb is not None and float(active_qb.get("dropbacks") or 0.0) < 80.0:
        active_qb["ypa"] = min(float(active_qb.get("ypa") or 6.4), 6.4)
        active_qb["comp"] = min(float(active_qb.get("comp") or 0.62), 0.62)
    if wrs and toggled(wrs[0]):
        drop += 1.3
    if rbs and toggled(rbs[0]):
        drop += 1.2
    home_spread = float(spec.get("homeSpread") or 0.0)
    total = spec.get("total")
    if total is None:
        implied = 22.0
    elif home:
        implied = (float(total) - home_spread) / 2.0
    else:
        implied = (float(total) + home_spread) / 2.0
    implied = max(9.0, implied - drop)
    p_fg = _clamp(0.18 * (1.0 - env["fg_pen"]), 0.08, 0.24)
    p_td = _clamp((implied / 11.0 - 3.0 * p_fg) / (7.0 - 3.0 * p_fg), 0.04, 0.40)
    league_catch = float(league.get("catch") or 0.64)
    league_open = float(league.get("open") or 0.72)
    league_sep = float(league.get("sep") or 2.9)
    live = [player for player in players if player["status"] != "out"]
    pace = side.get("pace")
    if not pace:
        pace = float(side.get("plays") or 5.6) * 11.0
    team_plays = _clamp(float(pace), 56.0, 62.0)
    for player in live:
        skill = float(player.get("skill_index") or 1.0)
        opp_mult = float(player.get("opp_pos_mult") or 1.0)
        hist = float(player.get("vs_opp_mult") or 1.0)
        env_mult = float(player.get("env_mult") or 1.0)
        success_mult = float(player.get("success_mult") or 1.0)
        pass_eff = 0.45 * skill + 0.30 * opp_mult + 0.15 * pass_trench + 0.10 * hist
        run_eff = 0.45 * skill + 0.30 * opp_mult + 0.15 * run_trench + 0.10 * hist
        ypr = float(player.get("ypr") or player.get("ypt") or 11.0)
        ypr *= _clamp(pass_eff, 0.92, 1.08) * _clamp(env_mult, 0.94, 1.06)
        player["_ypr"] = _clamp(ypr, 8.0, 14.5)
        yac, lg_yac = player.get("ngs_yac_oe"), league.get("ngs_yac_oe")
        if yac is not None and player.get("pos") in {"WR", "TE"}:
            base = 0.0 if lg_yac is None else float(lg_yac)
            player["_ypr"] = _clamp(player["_ypr"] * _clamp(1.0 + 0.04 * _clamp(float(yac) - base, -2, 2), 0.94, 1.10), 7.5, 15.0)
        raw_ypc = float(player.get("ypc") or 4.3) * _clamp(run_eff, 0.92, 1.08)
        # Small-sample YPC (a 6-carry RB3 at 4.8) shrinks harder toward the league 4.35.
        sample = sum(float(game.get("carries") or 0) for game in (player.get("role_log") or []))
        weight = 0.20 if sample < 15 else 0.35
        player["_ypc"] = _clamp(weight * raw_ypc + (1.0 - weight) * 4.35, 3.7, 5.05)
        # Run-gap only, no stacked DvP. Combined multiplier stays inside 0.97-1.03.
        player["_ypc"] = _clamp(player["_ypc"] * _clamp(1.0 + run_gap * 0.004, 0.97, 1.03), 3.55, 5.05)
        ryoe, lg_ryoe = player.get("ngs_ryoe"), league.get("ngs_ryoe")
        if ryoe is not None:
            base = 0.0 if lg_ryoe is None else float(lg_ryoe)
            player["_ypc"] = _clamp(player["_ypc"] * _clamp(1.0 + 0.05 * _clamp(float(ryoe) - base, -1.5, 1.5), 0.94, 1.10), 3.4, 5.3)
        ol = side.get("unit_ol") or {}
        rbwr, lg_rbwr = ol.get("rbwr"), league.get("rbwr")
        if rbwr is not None and lg_rbwr:
            player["_ypc"] = _clamp(player["_ypc"] * _clamp(1.0 + 0.05 * _clamp((float(rbwr) - float(lg_rbwr)) / 0.08, -1, 1), 0.94, 1.08), 3.4, 5.3)
        player["_carry"] = max(float(player.get("carry") or 0.0), 0.0) * _recency_mult(player, "car")
        open_pct = player.get("open_pct")
        if player["pos"] == "WR":
            cover = nickel_mult if _slot_heavy(player) else outside_mult
        elif player["pos"] in {"TE", "RB"}:
            cover = lb_mult
        else:
            cover = cov_mult
        cover *= float(player.get("cmp_mult") or 1.0)
        if player["pos"] in {"WR", "TE"} and open_pct is not None:
            sep = float(player.get("sep") or league_sep)
            player["_open"] = _clamp((0.85 + 0.15 * (float(open_pct) / league_open)) * (1.0 + (sep - league_sep) * 0.03) * cover, 0.85, 1.2)
        else:
            player["_open"] = cover
        player["catch"] = float(player.get("catch") or league_catch)
        rz_carry = float(player.get("rzCarry") or 0.0)
        league_rz = float(league.get("rz_carry") or 0.15)
        boost = 1.0 if rz_carry <= 0 else _clamp(rz_carry / league_rz, 0.4, 2.2)
        player["_td_boost"] = _clamp(0.5 + 0.5 * boost, 0.6, 1.8)
        weight = float(player.get("route_pct") or 0.0) * float(player.get("tprr") or 0.0)
        if weight <= 0:
            weight = float(player.get("target") or 0.0)
        if weight < 0.02:
            weight = 0.0
        player["_weight"] = weight * _clamp(hist, 0.94, 1.06) * _recency_mult(player, "tgt")
    from hub.nfl_sim import ensure_live_usage, restore_depth_chart
    ensure_live_usage(live)
    restore_depth_chart(live)
    for player in live:
        if player["pos"] == "QB":
            player["_qbStarter"] = player is active_qb
            if player is not active_qb:
                player["_carry"] = 0.0
    qb = active_qb
    proven = qb is not None and float(qb.get("dropbacks") or 0.0) >= 80.0
    if qb is not None:
        env_mult = float(qb.get("env_mult") or 1.0)
        qb["_comp"] = _clamp(float(qb.get("comp") or 0.64) * _clamp(env_mult, 0.96, 1.04) - env["comp_pen"], 0.56, 0.68 if proven else 0.62)
        qb["_int"] = _clamp(float(qb.get("intr") or 0.022), 0.012, 0.045)
        cap = 7.2 if proven else 6.05
        qb["_ypa_abs"] = _clamp(float(qb.get("ypa") or (7.1 if proven else 6.0)), 5.6, cap)
        qb["_ypa_abs"] = _clamp(qb["_ypa_abs"] * _clamp(1.0 + pass_gap * 0.003, 0.97, 1.03), 5.4, cap + 0.25)
    sack_adj = _qb_coverage(qb, opp, league, side)
    sack = (0.07 if drop else 0.055) + _clamp(-pass_gap * 0.0015, -0.012, 0.012) + sack_adj
    ensure_live_usage(live)
    catchers = [player for player in live if player["pos"] != "QB" and player["_weight"] > 0]
    _lift_alpha(catchers)
    _shape_carries(live)
    rushers = [player for player in live if player["_carry"] > 0]
    favored = (-home_spread if home else home_spread)
    rush_target = _clamp(25.0 + favored * 0.35, 21.0, 30.0)
    base_rate = _clamp(float(side.get("passRate") or 0.56) + float(side.get("proe") or 0.0) * 0.5, 0.50, 0.58)
    if qb is not None and not proven:
        base_rate = _clamp(base_rate - 0.06, 0.46, 0.52)
    pass_plays = _clamp(team_plays * base_rate, 30.0, 37.0)
    total_plays = pass_plays + rush_target
    from hub.nfl_sim import blend_market_role, anchor_targets
    blend_market_role(
        players, pass_plays=pass_plays, rush_target=rush_target, qb=qb,
        sack=0.07 if drop else 0.055, team_rush_ypg=side.get("team_rush_ypg"), run_gap=run_gap,
    )
    qb_rate = None if qb is None else qb.get("untargeted_rate")
    throwaway = anchor_targets(players, pass_plays, qb_rate)
    from hub.role_cap import apply_env_means, apply_high_usage_cap, apply_script_means, apply_weather_volume, clamp_depth_carries
    apply_high_usage_cap(players)
    for player in live:
        player["_base_tgt"] = float(player.get("_weight") or 0.0)
    from hub.nfl_sim import pull_receiving_yards
    pull_receiving_yards(live)
    _set_market_means(live, qb)
    apply_env_means(live, qb, env)
    apply_script_means(live, qb, favored)
    clamp_depth_carries(live)
    _tilt_man_zone(live, opp, league)
    from hub.nfl_sim import apply_qb_rush, anchor_team_targets, clamp_team_carries
    apply_qb_rush(players)
    if qb is not None and qb.get("_scr_add") and qb.get("_qbStarter"):
        qb["_gadget"] = max(0.0, float(qb.get("_gadget") or 0.0) + _clamp(float(qb["_scr_add"]) * pass_plays, -0.8, 0.8))
    clamp_team_carries(live, rush_target)
    weather_rush = apply_weather_volume(live, qb, env)
    anchor_team_targets(players, live, side, qb, pass_plays, throwaway)
    _set_touchdowns(live, implied)
    ensure_live_usage(live)
    catchers = [player for player in live if player["pos"] != "QB" and player["_weight"] > 0]
    rushers = [player for player in live if player["_carry"] > 0]
    inj = injury_impact(side, opp)
    sack = apply_injury_impact(live, qb, inj, sack)
    unit = {"lines": []}
    try:
        from hub.nfl_unit_rates import apply_unit_impact, unit_impact
        unit = unit_impact(side, opp, league)
        sack = apply_unit_impact(live, qb, unit, sack, league=league)
    except Exception:
        unit = {"lines": []}
    from hub.sim_guard import enforce_passing_guardrails
    guard_log = enforce_passing_guardrails(live, qb, str(side.get("team") or ""))
    if guard_log:
        print("sim guard:", "; ".join(guard_log), flush=True)
    wx_att = float((qb or {}).get("_cal_att") or 0.0)
    wx_car = sum(float(p.get("_gadget") or 0.0) for p in live if p.get("pos") == "RB" and str(p.get("status") or "") != "out")
    wx_plays = wx_att + wx_car
    return {
        "players": live,
        "qb": qb,
        "catchers": catchers,
        "rushers": rushers,
        "pass_rate": (wx_att / wx_plays) if wx_plays > 0 else pass_plays / total_plays,
        "plays": (wx_plays if wx_plays > 0 else total_plays) / 11.0,
        "weather_rush_add": weather_rush,
        "guard_log": guard_log,
        "sack": _clamp(sack, 0.035, 0.085),
        "throwaway": throwaway,
        "p_td": p_td,
        "p_fg": p_fg,
        "league_catch": league_catch,
        "injury_impact": inj,
        "unit_impact": unit,
    }


def _apply_locker_usage(player: dict) -> None:
    """Light usage nudge from Locker Room Chatter. Capped at ±6%."""
    blob = player.get("locker_room") if isinstance(player.get("locker_room"), dict) else None
    mult = None
    if blob and blob.get("usage_mult") is not None:
        try:
            mult = float(blob["usage_mult"])
        except (TypeError, ValueError):
            mult = None
    if mult is None:
        try:
            from hub.locker_room import usage_mult_for
            mult = usage_mult_for(player.get("name"), player.get("team"))
        except Exception:
            mult = 1.0
    try:
        mult = max(0.94, min(1.06, float(mult)))
    except (TypeError, ValueError):
        return
    if abs(mult - 1.0) < 1e-9:
        return
    player["target"] = float(player.get("target") or 0.0) * mult
    player["carry"] = float(player.get("carry") or 0.0) * mult
    if player.get("route_pct") is not None:
        try:
            player["route_pct"] = float(player["route_pct"]) * mult
        except (TypeError, ValueError):
            pass


def _copy_player(player: dict) -> dict:
    row = {
        "name": player.get("name"),
        "pos": player.get("pos") or "WR",
        "depth": 9 if player.get("depth") is None else int(player.get("depth")),
        "status": "out" if _is_out(player) else (player.get("status") or "active"),
        "forcedOut": bool(player.get("forcedOut")),
        "kept_extra": bool(player.get("kept_extra")),
        "target": float(player.get("target") or 0.0),
        "carry": float(player.get("carry") or 0.0),
        "route_pct": player.get("route_pct"),
        "tprr": player.get("tprr"),
        "ypr": player.get("ypr"),
        "ypt": player.get("ypt"),
        "ypc": player.get("ypc"),
        "ypa": player.get("ypa"),
        "comp": player.get("comp"),
        "catch": player.get("catch"),
        "ptd": player.get("ptd"),
        "intr": player.get("intr"),
        "rtd": player.get("rtd"),
        "skill_index": player.get("skill_index"),
        "opp_pos_mult": player.get("opp_pos_mult"),
        "vs_opp_mult": player.get("vs_opp_mult"),
        "dvp_rec": player.get("dvp_rec"),
        "dvp_yds": player.get("dvp_yds"),
        "dvp_rush": player.get("dvp_rush"),
        "dvp_pass": player.get("dvp_pass"),
        "env_mult": player.get("env_mult"),
        "success_mult": player.get("success_mult"),
        "open_pct": player.get("open_pct"),
        "sep": player.get("sep"),
        "yac_oe": player.get("yac_oe"),
        "cmp_mult": player.get("cmp_mult"),
        "rzCarry": player.get("rzCarry"),
        "rzTarget": player.get("rzTarget"),
        "madden_skill": player.get("madden_skill"),
        "dropbacks": player.get("dropbacks"),
        "splits": player.get("splits"),
        "espn_id": player.get("espn_id") or "",
        "bookPass": None if player.get("bookPass") is None else float(player.get("bookPass")),
        "bookComp": None if player.get("bookComp") is None else float(player.get("bookComp")),
        "bookPassTd": None if player.get("bookPassTd") is None else float(player.get("bookPassTd")),
        "td_over": None if player.get("td_over") is None else float(player.get("td_over")),
        "td_offers": _priced_offers(player.get("td_offers")),
        "rec_offers": _priced_offers(player.get("rec_offers")),
        "yard_offers": _priced_offers(player.get("yard_offers")),
        "rec_g": None if player.get("rec_g") is None else float(player.get("rec_g")),
        "att_pg": None if player.get("att_pg") is None else float(player.get("att_pg")),
        "comp_pg": None if player.get("comp_pg") is None else float(player.get("comp_pg")),
        "pass_yds_pg": None if player.get("pass_yds_pg") is None else float(player.get("pass_yds_pg")),
        "pass_td_pg": None if player.get("pass_td_pg") is None else float(player.get("pass_td_pg")),
        "td_pg": None if player.get("td_pg") is None else float(player.get("td_pg")),
        "bookRush": None if player.get("bookRush") is None else float(player.get("bookRush")),
        "bookRec": None if player.get("bookRec") is None else float(player.get("bookRec")),
        "bookTd": None if player.get("bookTd") is None else float(player.get("bookTd")),
        "rush_td_per": None if player.get("rush_td_per") is None else float(player.get("rush_td_per")),
        "rec_td_per": None if player.get("rec_td_per") is None else float(player.get("rec_td_per")),
        "any_yes": None if player.get("any_yes") is None else float(player.get("any_yes")),
        "rush_pg": float(player.get("rush_pg") or 0.0),
        "rec_pg": None if player.get("rec_pg") is None else float(player.get("rec_pg")),
        "tgt_pg": None if player.get("tgt_pg") is None else float(player.get("tgt_pg")),
        "tgt_pg_season": None if player.get("tgt_pg_season") is None else float(player.get("tgt_pg_season")),
        "bookRecs": None if player.get("bookRecs") is None else float(player.get("bookRecs")),
        "qb_rush_pg": None if player.get("qb_rush_pg") is None else float(player.get("qb_rush_pg")),
        "qb_rush_ypc": None if player.get("qb_rush_ypc") is None else float(player.get("qb_rush_ypc")),
        "usage_actual": player.get("usage_actual") or None,
        "season": player.get("season") or None,
        "game_log": player.get("game_log") or [],
        "rush_recent": None if player.get("rush_recent") is None else float(player.get("rush_recent")),
        "role_log": player.get("role_log") or [],
        "role_carries": None if player.get("role_carries") is None else float(player.get("role_carries")),
        "role_targets": None if player.get("role_targets") is None else float(player.get("role_targets")),
        "role_n": player.get("role_n") or 0,
        "return_ramp": None if player.get("return_ramp") is None else float(player.get("return_ramp")),
        "slot_rate": None if player.get("slot_rate") is None else float(player.get("slot_rate")),
        "adot": None if player.get("adot") is None else float(player.get("adot")),
        "role": player.get("role"),
        "man_ypt": None if player.get("man_ypt") is None else float(player.get("man_ypt")),
        "zone_ypt": None if player.get("zone_ypt") is None else float(player.get("zone_ypt")),
        "split_n": None if player.get("split_n") is None else float(player.get("split_n")),
        "qb_base_comp": player.get("qb_base_comp"),
        "qb_base_ypa": player.get("qb_base_ypa"),
        "qb_base_sack": player.get("qb_base_sack"),
        "qb_base_int": player.get("qb_base_int"),
        "qb_blitz_comp": player.get("qb_blitz_comp"),
        "qb_blitz_ypa": player.get("qb_blitz_ypa"),
        "qb_blitz_sack": player.get("qb_blitz_sack"),
        "qb_blitz_td": player.get("qb_blitz_td"),
        "qb_blitz_int": player.get("qb_blitz_int"),
        "qb_blitz_n": player.get("qb_blitz_n"),
        "qb_press_comp": player.get("qb_press_comp"),
        "qb_press_ypa": player.get("qb_press_ypa"),
        "qb_press_sack": player.get("qb_press_sack"),
        "qb_press_int": player.get("qb_press_int"),
        "qb_press_scr": player.get("qb_press_scr"),
        "qb_clean_comp": player.get("qb_clean_comp"),
        "qb_clean_ypa": player.get("qb_clean_ypa"),
        "qb_clean_sack": player.get("qb_clean_sack"),
        "qb_clean_int": player.get("qb_clean_int"),
        "qb_clean_scr": player.get("qb_clean_scr"),
        "qb_press_n": player.get("qb_press_n"),
        "qb_press_n_2026": player.get("qb_press_n_2026"),
        "qb_press_faced_pct": player.get("qb_press_faced_pct"),
        "qb_press_faced_n": player.get("qb_press_faced_n"),
        "press_source": player.get("press_source"),
        "unit": player.get("unit"),
        "edge_side": player.get("edge_side"),
        "time_to_throw": player.get("time_to_throw"),
        "time_to_throw_n": player.get("time_to_throw_n"),
        "rz_tgt_share": player.get("rz_tgt_share"),
        "rz_car_share": player.get("rz_car_share"),
        "gl_tgt_share": player.get("gl_tgt_share"),
        "gl_car_share": player.get("gl_car_share"),
        "trend": player.get("trend"),
        "tgt_share_szn": player.get("tgt_share_szn"),
        "tgt_share_l3": player.get("tgt_share_l3"),
        "car_share_szn": player.get("car_share_szn"),
        "car_share_l3": player.get("car_share_l3"),
        "snap_pct_szn": player.get("snap_pct_szn"),
        "snap_pct_l3": player.get("snap_pct_l3"),
        "ngs_aggr": player.get("ngs_aggr"),
        "ngs_cpoe": player.get("ngs_cpoe"),
        "ngs_air_yards": player.get("ngs_air_yards"),
        "ngs_sep": player.get("ngs_sep"),
        "ngs_cushion": player.get("ngs_cushion"),
        "ngs_yac_oe": player.get("ngs_yac_oe"),
        "ngs_catch_pct": player.get("ngs_catch_pct"),
        "ngs_ryoe": player.get("ngs_ryoe"),
        "ngs_rush_eff": player.get("ngs_rush_eff"),
        "ngs_box8": player.get("ngs_box8"),
        "qb_man_ypa": player.get("qb_man_ypa"),
        "qb_zone_ypa": player.get("qb_zone_ypa"),
        "qb_man_comp": player.get("qb_man_comp"),
        "qb_zone_comp": player.get("qb_zone_comp"),
        "qb_man_n": player.get("qb_man_n"),
        "team": player.get("team"),
        "locker_room": player.get("locker_room"),
        "practice": player.get("practice"),
    }
    _apply_locker_usage(row)
    _apply_practice_usage(row)
    return row


def _apply_practice_usage(player: dict) -> None:
    """v48: Questionable players lose the practice-graded snap share (0.85-1.0)."""
    from hub.model_v48 import practice_mult
    mult = practice_mult(player)
    if mult >= 0.999:
        return
    player["target"] = float(player.get("target") or 0.0) * mult
    player["carry"] = float(player.get("carry") or 0.0) * mult
    if player.get("route_pct") is not None:
        try:
            player["route_pct"] = float(player["route_pct"]) * mult
        except (TypeError, ValueError):
            pass


def _poisson_sf(lam: float, threshold: int) -> float:
    import math
    if threshold <= 0:
        return 1.0
    term = math.exp(-lam)
    total = term
    for index in range(1, threshold):
        term *= lam / index
        total += term
    return max(0.0, min(1.0, 1.0 - total))


def _lam_for(threshold: int, probability: float) -> float:
    lo, hi = 0.02, 16.0
    for _ in range(28):
        mid = (lo + hi) / 2.0
        if _poisson_sf(mid, threshold) > probability:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2.0


def _prop_mean(season, line, *, abs_band: float | None = None, pct_band: float | None = None):
    """45% of the player's own rate and 55% of the posted line, then a tight band."""
    if season is None and line is None:
        return None
    if season is not None and line is not None:
        value = 0.45 * float(season) + 0.55 * float(line)
    elif line is not None:
        value = float(line)
    else:
        value = float(season)
    if line is not None and float(line) > 0:
        posted = float(line)
        if abs_band is not None:
            value = min(max(value, posted - abs_band), posted + abs_band)
        elif pct_band is not None:
            value = min(max(value, posted * (1.0 - pct_band)), posted * (1.0 + pct_band))
    return max(0.0, value)


def _spread(rng, mean: float, cv: float) -> float:
    """Game-total draw. Wide enough that a mean sitting on the line hits about half the time."""
    if mean <= 0:
        return 0.0
    import math
    u1 = max(rng(), 1e-12)
    u2 = rng()
    z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
    return max(0.0, mean + z * mean * cv)


def _priced_offers(offers) -> list[dict]:
    cleaned = []
    for offer in offers or []:
        if offer.get("line") is None or offer.get("over") in (None, ""):
            continue
        cleaned.append({"line": float(offer["line"]), "over": float(offer["over"])})
    return cleaned


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _normsinv(p: float) -> float:
    """Acklam's inverse normal, shared with the browser engine."""
    p = min(max(float(p), 1e-6), 1.0 - 1e-6)
    a = (-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.3577518672690, -30.66479806614716, 2.506628277459239)
    b = (-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572)
    c = (-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783)
    d = (0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416)
    plow, phigh = 0.02425, 0.97575
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)


def _yard_mean(season, line, price, cv: float = 0.42) -> float:
    """Yard mean whose P(X > line) sits within 3 points of the posted over."""
    american = float(price)
    market_p = 100.0 / (american + 100.0) if american > 0 else abs(american) / (abs(american) + 100.0)
    if season is not None and float(season) > 0:
        model_p = 1.0 - _phi((float(line) - float(season)) / (cv * float(season)))
    else:
        model_p = market_p
    blended = 0.45 * model_p + 0.55 * market_p
    blended = min(max(blended, market_p - 0.03), market_p + 0.03)
    blended = min(max(blended, 0.04), 0.96)
    z = _normsinv(1.0 - blended)
    denom = 1.0 + z * cv
    if abs(denom) < 0.08:
        return float(line)
    return max(0.0, float(line) / denom)


def _td_lambda(rate: float, line, price) -> float:
    """Poisson mean whose P(X >= line+0.5) sits within 3 points of the posted over."""
    threshold = int(float(line)) + 1
    american = float(price)
    if -100.0 < american < 100.0:
        american = 100.0 if american >= 0 else -100.0  # not a real American price (e.g. an averaged -4): treat as even money
    market_p = 100.0 / (american + 100.0) if american > 0 else abs(american) / (abs(american) + 100.0)
    model_p = _poisson_sf(float(rate), threshold)
    blended = 0.45 * model_p + 0.55 * market_p
    blended = min(max(blended, market_p - 0.03), market_p + 0.03)
    return _lam_for(threshold, min(max(blended, 0.02), 0.95))


FIT_SCALE_MIN = 0.6
FIT_SCALE_MAX = 1.3


def _fit_skill(skill: list[dict], book_key: str, cal_key: str, target, total: float) -> None:
    """Give unpriced players the leftover. A posted line stays on that line."""
    if target is None or not (float(target) > 0 and total > 0):
        return
    flexible = [player for player in skill if player.get(book_key) is None and player.get(cal_key)]
    flex = sum(float(player[cal_key]) for player in flexible)
    pinned = total - flex
    if flex <= 0:
        return
    # Unpriced players absorb only a modest share of any gap; never multiply
    # a low-usage player's own rate several times over (Croskey-Merritt 8 -> 43 rec yds).
    scale = (float(target) - pinned) / flex
    scale = min(FIT_SCALE_MAX, max(FIT_SCALE_MIN, scale))
    for player in flexible:
        player[cal_key] = float(player[cal_key]) * scale


def starter_volume(qb: dict | None, att=None) -> bool:
    """True when a packed per-game attempt rate is already starter-sized."""
    if qb is None:
        return False
    if att is not None:
        return float(att) >= 15.0
    return float(qb.get("dropbacks") or 0.0) >= 80.0


def passing_priors(qb: dict, att, comp, pyd, ptd):
    """Fill missing starter passing means so a short sample cannot emit 0 TDs or a mid-40s completion rate."""
    league_att, league_cmp, league_ypa, league_tda, min_cmp = 32.0, 0.645, 7.0, 0.046, 0.55
    cmp_rt = min(0.75, max(min_cmp, float(qb.get("comp") or qb.get("qb_base_comp") or league_cmp)))
    ypa = min(8.5, max(6.0, float(qb.get("ypa") or qb.get("qb_base_ypa") or league_ypa)))
    tda = min(0.08, max(0.035, float(qb.get("ptd") or league_tda)))
    filled_comp = False
    if att is None:
        att = league_att
    att = min(42.0, max(24.0, float(att)))
    if comp is None:
        comp = att * cmp_rt
        filled_comp = True
    if pyd is None:
        pyd = att * ypa
    if ptd is None or float(ptd) < 0.15:
        ptd = min(2.2, max(1.0, att * tda))
    if filled_comp and att > 0 and float(comp) / att < min_cmp:
        comp = att * min_cmp
    return att, comp, pyd, ptd


VOLUME_FLAGS: list[dict] = []


def _flag_volume(player: dict, kind: str, value, bound, detail: str) -> None:
    row = {
        "player": player.get("name"),
        "team": player.get("team") or player.get("club"),
        "pos": player.get("pos"),
        "kind": kind,
        "value": None if value is None else round(float(value), 3),
        "bound": bound,
        "detail": detail,
    }
    VOLUME_FLAGS.append(row)
    print("volume clamp:", row["player"], kind, detail, flush=True)


def _clamp_calibrated_volume(players: list[dict], qb: dict | None) -> None:
    """Keep completion rate, yards/completion, and yards/reception in a real NFL range."""
    if qb is not None:
        att = qb.get("_cal_att")
        comp = qb.get("_cal_comp")
        pyd = qb.get("_cal_pyd")
        if att not in (None, 0) and comp is not None:
            rate = float(comp) / float(att)
            if rate < 0.55:
                _flag_volume(qb, "comp_pct", rate, 0.55, f"{comp:.1f}/{att:.1f} = {rate:.1%} below 55%")
                qb["_cal_comp"] = float(att) * 0.55
                comp = qb["_cal_comp"]
            elif rate > 0.75:
                _flag_volume(qb, "comp_pct", rate, 0.75, f"{comp:.1f}/{att:.1f} = {rate:.1%} above 75%")
                qb["_cal_comp"] = float(att) * 0.75
                comp = qb["_cal_comp"]
        if comp not in (None, 0) and pyd is not None:
            ypc = float(pyd) / float(comp)
            if ypc < 8.0:
                _flag_volume(qb, "yards_per_comp", ypc, 8.0, f"{pyd:.1f}/{comp:.1f} = {ypc:.1f} below 8")
                qb["_cal_pyd"] = float(comp) * 8.0
            elif ypc > 14.0:
                _flag_volume(qb, "yards_per_comp", ypc, 14.0, f"{pyd:.1f}/{comp:.1f} = {ypc:.1f} above 14")
                qb["_cal_pyd"] = float(comp) * 14.0
    for player in players:
        # RB receiving YPR often sits under 8; this clamp is for pass catchers.
        if player.get("pos") not in {"WR", "TE"}:
            continue
        rec = player.get("_cal_rec")
        yds = player.get("_cal_yds")
        if rec not in (None, 0) and yds is not None:
            ypr = float(yds) / float(rec)
            if ypr < 8.0:
                _flag_volume(player, "yards_per_rec", ypr, 8.0, f"{yds:.1f}/{rec:.1f} = {ypr:.1f} below 8")
                player["_cal_yds"] = float(rec) * 8.0
            elif ypr > 14.0:
                _flag_volume(player, "yards_per_rec", ypr, 14.0, f"{yds:.1f}/{rec:.1f} = {ypr:.1f} above 14")
                player["_cal_yds"] = float(rec) * 14.0



def audit_pass_volume(payload: dict) -> list[dict]:
    """Log any QB or pass-catcher means that still sit outside a real NFL range."""
    flags = []
    for player in payload.get("players") or []:
        stats = player.get("stats") or {}
        def mean(stat):
            block = stats.get(stat) or {}
            return block.get("mean")
        if player.get("pos") == "QB" and player.get("qb1"):
            att, comp, pyd = mean("pass_att"), mean("completions"), mean("pass_yds")
            if att and att > 0 and comp is not None:
                rate = float(comp) / float(att)
                if rate < 0.55 or rate > 0.75:
                    flags.append({"player": player.get("name"), "team": player.get("team"), "kind": "comp_pct", "value": round(rate, 3), "detail": f"{comp:.1f} comps / {att:.1f} att"})
            if comp and comp > 0 and pyd is not None:
                ypc = float(pyd) / float(comp)
                if ypc < 8.0 or ypc > 14.0:
                    flags.append({"player": player.get("name"), "team": player.get("team"), "kind": "yards_per_comp", "value": round(ypc, 2), "detail": f"{pyd:.1f} yds / {comp:.1f} comps"})
        if player.get("pos") in {"WR", "TE"}:
            rec, yds = mean("receptions"), mean("rec_yds")
            if rec and rec > 0 and yds is not None:
                ypr = float(yds) / float(rec)
                if ypr < 8.0 or ypr > 14.0:
                    flags.append({"player": player.get("name"), "team": player.get("team"), "kind": "yards_per_rec", "value": round(ypr, 2), "detail": f"{yds:.1f} yds / {rec:.1f} rec"})
    for row in flags:
        print("volume audit:", row["player"], row["kind"], row["detail"], "value", row["value"], flush=True)
    return flags


def _dvp(player: dict, key: str) -> float:
    try:
        return min(1.15, max(0.85, float(player.get(key) or 1.0)))
    except (TypeError, ValueError):
        return 1.0


def _set_market_means(players: list[dict], qb: dict | None) -> None:
    """Pin every listed market to the player's rate. Vacated targets already sit in _base_tgt.

    v48: receptions price off a negative binomial and yards off a gamma (backtested 2024-2026),
    and a Questionable tag scales the season rate by the practice-graded snap haircut.
    """
    from hub.model_v48 import REC_CV, practice_mult, rec_lambda, yard_center
    skill = [player for player in players if player.get("pos") in {"WR", "TE", "RB"} and player.get("status") != "out"]
    for player in skill:
        base_tgt = player.get("_base_tgt")
        if base_tgt is None:
            base_tgt = player.get("_weight")
        season_rec = player.get("rec_g")
        if season_rec is None and base_tgt is not None:
            season_rec = float(base_tgt) * max(0.45, float(player.get("catch") or 0.64)) * 0.85
        season_yds = player.get("rec_pg")
        if season_yds is None and season_rec is not None:
            season_yds = float(season_rec) * float(player.get("ypr") or player.get("_ypr") or 10.0)
        # Defense vs position: what this defense allows to his position, opponent-adjusted (0.85-1.15).
        if season_rec is not None:
            season_rec = float(season_rec) * _dvp(player, "dvp_rec")
        if season_yds is not None:
            season_yds = float(season_yds) * _dvp(player, "dvp_yds")
        haircut = practice_mult(player)
        if season_rec is not None:
            season_rec = float(season_rec) * haircut
        if season_yds is not None:
            season_yds = float(season_yds) * haircut
        rec_lams = [
            rec_lambda(float(season_rec), offer["line"], offer["over"])
            for offer in (player.get("rec_offers") or [])
            if season_rec is not None
        ]
        yard_means = [
            yard_center(season_yds, offer["line"], offer["over"], REC_CV)
            for offer in (player.get("yard_offers") or [])
        ]
        player["_cal_rec"] = sum(rec_lams) / len(rec_lams) if rec_lams else _prop_mean(season_rec, player.get("bookRecs"), abs_band=0.0)
        player["_cal_yds"] = sum(yard_means) / len(yard_means) if yard_means else _prop_mean(season_yds, player.get("bookRec"), pct_band=0.05)
        td_rate = player.get("td_pg")
        if td_rate is None:
            td_rate = float(player.get("rtd") or 0.0) + float(player.get("ptd") or 0.0)
        book = player.get("bookTd")
        model_p = 1.0 - math.exp(-max(float(td_rate or 0.0), 0.0))
        if book is not None:
            blended = 0.45 * model_p + 0.55 * float(book)
            player["_cal_any"] = min(max(blended, float(book) * 0.90), float(book) * 1.10)
        else:
            player["_cal_any"] = model_p
    if qb is None:
        return
    att = qb.get("att_pg")
    comp = qb.get("comp_pg")
    pyd = qb.get("pass_yds_pg")
    ptd = qb.get("pass_td_pg")
    # A relief-sized attempt rate is ignored; missing starter fields get shrinkage floors.
    if att is not None and float(att) < 15.0:
        att = comp = pyd = ptd = None
    att, comp, pyd, ptd = passing_priors(qb, att, comp, pyd, ptd)
    if pyd is None and att is not None:
        pyd = float(att) * float(qb.get("ypa") or 6.5)
    if pyd is not None:
        pyd = float(pyd) * _dvp(qb, "dvp_pass")
    qb_cut = practice_mult(qb)
    if qb_cut < 1.0:
        att = None if att is None else float(att) * qb_cut
        comp = None if comp is None else float(comp) * qb_cut
        pyd = None if pyd is None else float(pyd) * qb_cut
    qb["_cal_att"] = _prop_mean(att, None)
    qb["_cal_comp"] = _prop_mean(comp, qb.get("bookComp"), abs_band=0.40)
    qb["_cal_pyd"] = _prop_mean(pyd, qb.get("bookPass"), pct_band=0.05)
    line = qb.get("bookPassTd")
    price = qb.get("td_over")
    lams = []
    if ptd is not None:
        for offer in qb.get("td_offers") or []:
            lams.append(_td_lambda(float(ptd), offer["line"], offer["over"]))
    if lams:
        qb["_cal_ptd"] = sum(lams) / len(lams)
    elif line is not None and price not in (None, "") and ptd is not None:
        qb["_cal_ptd"] = _td_lambda(float(ptd), line, price)
    else:
        center = 0.85 if line is not None and float(line) <= 0.5 else line
        qb["_cal_ptd"] = _prop_mean(ptd, center, abs_band=0.25)
    skill_rec = sum(float(player.get("_cal_rec") or 0.0) for player in skill)
    skill_yds = sum(float(player.get("_cal_yds") or 0.0) for player in skill)
    if qb.get("_cal_comp") is None:
        qb["_cal_comp"] = skill_rec or None
    if qb.get("_cal_pyd") is None:
        qb["_cal_pyd"] = skill_yds or None
    if qb.get("_cal_att") is not None:
        qb["_cal_att"] = min(42.0, max(24.0, float(qb["_cal_att"])))
        # v88: fewer attempts, more yards per attempt. Completions keep their rate.
        before = float(qb["_cal_att"])
        after = max(24.0, before - float(V88["qb_att_delta"]))
        ratio = after / before
        qb["_cal_att"] = after
        if qb.get("_cal_comp") is not None:
            qb["_cal_comp"] = float(qb["_cal_comp"]) * ratio
        if qb.get("_cal_pyd") is not None:
            qb["_cal_pyd"] = float(qb["_cal_pyd"]) * ratio * float(V88["qb_ypa_mult"])
    _clamp_calibrated_volume(skill, qb)
    comp_target = qb.get("_cal_comp")
    yard_target = qb.get("_cal_pyd")
    _fit_skill(skill, "bookRecs", "_cal_rec", comp_target, skill_rec)
    _fit_skill(skill, "bookRec", "_cal_yds", yard_target, skill_yds)
    _clamp_calibrated_volume(skill, qb)


def _apportion(total: int, weights: list[float]) -> list[int]:
    if total <= 0 or not weights:
        return [0 for _ in weights]
    pool = sum(weights) or 1.0
    exact = [total * weight / pool for weight in weights]
    base = [int(value) for value in exact]
    left = total - sum(base)
    order = sorted(range(len(weights)), key=lambda index: (exact[index] - base[index], -index), reverse=True)
    for index in order[:left]:
        base[index] += 1
    return base


def _set_touchdowns(players: list[dict], implied: float) -> None:
    """Rush and receiving touchdowns from each player's own rate, then the anytime price."""
    import math
    scale = _clamp(float(implied) / 22.5, 0.72, 1.35)
    live = []
    for player in players:
        if player.get("status") == "out":
            player["_lam_rtd"] = 0.0
            player["_lam_ctd"] = 0.0
            continue
        carries = float(player.get("_gadget") or 0.0)
        if carries <= 0 and player.get("pos") == "QB":
            carries = float(player.get("qb_rush_pg") or 0.0)
        recs = player.get("_cal_rec")
        if recs is None:
            recs = player.get("rec_g") or 0.0
        if player.get("pos") == "QB":
            recs = 0.0
        rush_per = player.get("rush_td_per")
        if rush_per is None:
            rush_per = player.get("rtd") or 0.0
        rec_per = player.get("rec_td_per")
        if rec_per is None:
            rec_per = player.get("ptd") or 0.0
        player["_lam_rtd"] = max(0.0, carries * float(rush_per) * scale) * _zone_td_mult(player, "car")
        player["_lam_ctd"] = max(0.0, float(recs) * float(rec_per) * scale) * _zone_td_mult(player, "tgt")
        live.append(player)
    total = sum(float(player["_lam_rtd"]) + float(player["_lam_ctd"]) for player in live)
    target = max(0.8, float(implied) / 7.0)
    if total > 0:
        factor = _clamp(target / total, 0.45, 1.7)
        for player in live:
            player["_lam_rtd"] = float(player["_lam_rtd"]) * factor
            player["_lam_ctd"] = float(player["_lam_ctd"]) * factor
    for player in live:
        _anchor_anytime(player)


def _anchor_anytime(player: dict) -> None:
    import math
    rush = float(player.get("_lam_rtd") or 0.0)
    rec = float(player.get("_lam_ctd") or 0.0)
    have = rush + rec
    model = 1.0 - math.exp(-have) if have > 0 else 0.0
    price = player.get("any_yes")
    if price not in (None, ""):
        american = float(price)
        market = 100.0 / (american + 100.0) if american > 0 else abs(american) / (abs(american) + 100.0)
    elif player.get("bookTd") is not None:
        market = float(player["bookTd"])
    else:
        # No book price: lift the raw model before it is used (v88).
        if have > 0:
            factor = -math.log(max(1e-6, 1.0 - v88_td(model, player.get("pos")))) / have
            player["_lam_rtd"] = rush * factor
            player["_lam_ctd"] = rec * factor
        return
    blended = 0.45 * model + 0.55 * market
    blended = min(max(blended, market - 0.03), market + 0.03)
    blended = v88_td(blended, player.get("pos"))
    # Week 9 & 15: anytime yes of +150 or longer (market <= 40%), and QB rushing-TD props, must not exceed the market price.
    is_longshot = (price not in (None, "") and float(price) >= 150) or (market <= 0.40)
    if is_longshot or player.get("pos") == "QB":
        blended = min(blended, market)
    blended = min(max(blended, 0.005), 0.85)
    want = -math.log(max(1e-6, 1.0 - blended))
    if have <= 0:
        if player.get("pos") == "QB":
            player["_lam_rtd"] = want
            player["_lam_ctd"] = 0.0
        elif player.get("pos") == "RB":
            player["_lam_rtd"] = want * 0.72
            player["_lam_ctd"] = want * 0.28
        else:
            player["_lam_rtd"] = want * 0.08
            player["_lam_ctd"] = want * 0.92
        return
    factor = want / have
    player["_lam_rtd"] = rush * factor
    player["_lam_ctd"] = rec * factor


def _redraw_markets(side: dict, rng, trials: int, team_pass: list[float], own_score=None, opp_score=None, favored_by=None, total=None, snap_volume: bool = True) -> None:
    """Replace pass and receiving boxes with draws centered on each player's own rate."""
    from hub.nfl_volume import draw_frac, expected_frac, scale_trial
    from hub.model_v48 import ATT_R, CAR_R, COMP_R, PASS_CV, REC_CV, REC_R, RUSH_CV, nb_draw, skew_yards
    import math
    players = side.get("players") or []
    qb = side.get("qb")
    skill = [player for player in players if player.get("_cal_rec") is not None or player.get("_cal_yds") is not None]
    if qb is None and not skill:
        return
    own_pass = qb is not None and (qb.get("_cal_comp") is not None or qb.get("_cal_pyd") is not None)
    backs = [player for player in players if player.get("pos") == "RB" and float(player.get("_gadget") or 0.0) > 0]
    for trial in range(trials):
        for player in backs:
            carries = nb_draw(rng, float(player["_gadget"]), CAR_R)
            yards = skew_yards(rng, float(player["_gadget"]) * float(player.get("_ypc") or 4.4), RUSH_CV, align="mean")
            player["box"]["car"][trial] = float(carries)
            player["box"]["ryd"][trial] = yards
        caught = 0
        gained = 0.0
        for player in skill:
            rec_mean = float(player.get("_cal_rec") or 0.0)
            count = nb_draw(rng, rec_mean, REC_R)
            yard_mean = float(player.get("_cal_yds") or 0.0)
            yards = skew_yards(rng, yard_mean, REC_CV)
            player["box"]["rec"][trial] = float(count)
            player["box"]["cyd"][trial] = yards
            player["box"]["tgt"][trial] = float(_poisson(rng, max(rec_mean / 0.62, count)))
            player["box"]["rtd"][trial] = float(_poisson(rng, float(player.get("_lam_rtd") or 0.0)))
            player["box"]["ctd"][trial] = float(_poisson(rng, float(player.get("_lam_ctd") or 0.0)))
            caught += count
            gained += yards
        if qb is None:
            continue
        qb["box"]["rtd"][trial] = float(_poisson(rng, float(qb.get("_lam_rtd") or 0.0)))
        if own_pass:
            qb["box"]["comp"][trial] = float(nb_draw(rng, float(qb.get("_cal_comp") or caught), COMP_R))
            qb["box"]["pyd"][trial] = skew_yards(rng, float(qb.get("_cal_pyd") or gained), PASS_CV, 700.0)
        else:
            qb["box"]["comp"][trial] = float(caught)
            qb["box"]["pyd"][trial] = gained
        att = qb.get("_cal_att")
        if att is None:
            qb["box"]["att"][trial] = float(max(qb["box"]["att"][trial], qb["box"]["comp"][trial]))
        else:
            # Draw the misses on top of the completions so the mean stays on the attempts line.
            gap = max(0.5, float(att) - float(qb.get("_cal_comp") or 0.0))
            qb["box"]["att"][trial] = float(int(qb["box"]["comp"][trial]) + nb_draw(rng, gap, ATT_R / 2.5))
        ptd = qb.get("_cal_ptd")
        # Keep the drive-loop total when no prior exists. Never force a starter to 0 TDs.
        if ptd is not None:
            qb["box"]["ptd"][trial] = float(_poisson(rng, float(ptd)))
        if snap_volume:
            margin = None if own_score is None or opp_score is None else float(own_score[trial]) - float(opp_score[trial])
            from hub.role_cap import apply_script_trial
            apply_script_trial(players, qb, trial, margin, favored_by)
            fracs = {}
            expected = {}
            for player in players:
                fracs[id(player)] = draw_frac(player, rng, margin=margin, favored_by=favored_by, total=total, typical=player.get("snap_pct"))
                expected[id(player)] = expected_frac(player.get("pos"), favored_by, total)
            scale_trial(players, fracs, trial, qb=qb, expected=expected)
        from hub.role_cap import clamp_depth_trial
        clamp_depth_trial(players, trial)
        if qb is not None and own_pass:
            from hub.sim_guard import SKILL, reconcile_receiving_trial
            reconcile_receiving_trial([player for player in skill if player.get("pos") in SKILL], qb, trial, rng)
        team_pass[trial] = qb["box"]["pyd"][trial] if qb and qb.get("box") and qb["box"].get("pyd") else team_pass[trial]


# Gaussian-copula loadings. pass, margin, total, compete, player, noise.
# Tuned so simulated Pearson matches nflverse 2021-2025 within about 0.05.
# Marginals are only reordered, never resampled.
COUPLE_W = {
    "qb_pyd": (1.05, 0.28, 0.62, 0.00, 0.00, 0.48),
    "qb_att": (0.95, 0.10, 0.25, 0.00, 0.00, 0.55),
    "qb_comp": (1.00, 0.16, 0.30, 0.00, 0.00, 0.45),
    "qb_ptd": (0.70, 0.12, 0.35, 0.00, 0.00, 0.70),
    "wr1_yds": (0.82, 0.16, 0.34, 0.78, 0.95, 0.62),
    "wr1_rec": (0.66, 0.10, 0.26, 0.48, 0.95, 0.72),
    "wr2_yds": (0.74, 0.12, 0.30, -0.82, 0.95, 0.62),
    "wr2_rec": (0.48, 0.06, 0.14, -0.50, 0.95, 0.84),
    "te_yds": (0.48, 0.09, 0.20, 0.08, 0.95, 0.80),
    "te_rec": (0.38, 0.07, 0.15, 0.05, 0.95, 0.84),
    "rb_rush": (-0.16, 0.32, 0.00, 0.00, 0.00, 0.94),
    "rb_rec_yds": (0.48, 0.06, 0.18, 0.00, 0.90, 0.70),
    "rb_rec": (0.40, 0.04, 0.14, 0.00, 0.90, 0.78),
    "other_yds": (0.40, 0.06, 0.16, 0.00, 0.85, 0.75),
    "other_rec": (0.32, 0.04, 0.12, 0.00, 0.85, 0.82),
}
EMPIRICAL_CORR = {
    "qb_wr1_yds": 0.498,
    "qb_wr1_rec": 0.404,
    "qb_wr2_yds": 0.433,
    "qb_wr2_rec": 0.339,
    "qb_te_yds": 0.353,
    "qb_te_rec": 0.284,
    "qb_rb_rush": -0.090,
    "opp_qb": 0.146,
    "wr_wr_yds": 0.037,
    "wr_wr_rec": 0.078,
    "same_rec_yds": 0.777,
    "rb_margin": 0.314,
    "qb_margin": 0.184,
}


def _gauss(rng) -> float:
    u = max(1e-12, rng())
    v = rng()
    return math.sqrt(-2.0 * math.log(u)) * math.cos(math.tau * v)


def _standard(values: list[float]) -> list[float]:
    n = len(values)
    if not n:
        return []
    mean = sum(values) / n
    var = sum((value - mean) ** 2 for value in values) / n
    sd = math.sqrt(var)
    if sd < 1e-9:
        return [0.0] * n
    return [(value - mean) / sd for value in values]


def _reorder(series: list[float], latent: list[float]) -> None:
    if max(series) - min(series) < 1e-9:
        return
    order = sorted(range(len(series)), key=lambda index: (latent[index], index))
    ranked = sorted(series)
    paired = [0.0] * len(series)
    for rank, index in enumerate(order):
        paired[index] = ranked[rank]
    series[:] = paired


def _mix(n: int, parts: list[tuple[float, list[float]]]) -> list[float]:
    out = [0.0] * n
    for weight, vector in parts:
        if not weight:
            continue
        for index in range(n):
            out[index] += weight * vector[index]
    return out


def _noise(rng, n: int) -> list[float]:
    return [_gauss(rng) for _ in range(n)]


def _roles(side: dict) -> tuple[list[dict], list[dict], list[dict]]:
    def live(pos: str) -> list[dict]:
        group = [player for player in side["players"] if player.get("pos") == pos and player.get("status") != "out"]
        group.sort(key=lambda player: player.get("depth") if player.get("depth") is not None else 99)
        return group
    return live("WR"), live("TE"), live("RB")


def _couple_side(side: dict, margin: list[float], total: list[float], rng) -> None:
    n = len(margin)
    if n < 8:
        return
    volume = _noise(rng, n)
    compete = _noise(rng, n)
    players = {}
    for player in side["players"]:
        players[id(player)] = _noise(rng, n)

    def latent(kind: str, player: dict) -> list[float]:
        w = COUPLE_W[kind]
        return _mix(n, (
            (w[0], volume),
            (w[1], margin),
            (w[2], total),
            (w[3], compete),
            (w[4], players[id(player)]),
            (w[5], _noise(rng, n)),
        ))

    qb = side.get("qb")
    if qb is not None:
        for key, kind in (("pyd", "qb_pyd"), ("att", "qb_att"), ("comp", "qb_comp"), ("ptd", "qb_ptd")):
            _reorder(qb["box"][key], latent(kind, qb))
    wrs, tes, rbs = _roles(side)
    assigned = set()
    for index, player in enumerate(wrs[:2]):
        kind = "wr1" if index == 0 else "wr2"
        _reorder(player["box"]["cyd"], latent(kind + "_yds", player))
        _reorder(player["box"]["rec"], latent(kind + "_rec", player))
        assigned.add(id(player))
    if tes:
        _reorder(tes[0]["box"]["cyd"], latent("te_yds", tes[0]))
        _reorder(tes[0]["box"]["rec"], latent("te_rec", tes[0]))
        assigned.add(id(tes[0]))
    if rbs:
        _reorder(rbs[0]["box"]["ryd"], latent("rb_rush", rbs[0]))
        _reorder(rbs[0]["box"]["cyd"], latent("rb_rec_yds", rbs[0]))
        _reorder(rbs[0]["box"]["rec"], latent("rb_rec", rbs[0]))
        assigned.add(id(rbs[0]))
    for player in side["players"]:
        if id(player) in assigned or player is qb:
            continue
        if player.get("pos") not in {"WR", "TE", "RB"}:
            continue
        _reorder(player["box"]["cyd"], latent("other_yds", player))
        _reorder(player["box"]["rec"], latent("other_rec", player))


def _couple_game(away: dict, home: dict, score_away: list[float], score_home: list[float], rng) -> None:
    n = len(score_away)
    if n < 8:
        return
    total = _standard([score_away[index] + score_home[index] for index in range(n)])
    margin = _standard([score_home[index] - score_away[index] for index in range(n)])
    _couple_side(away, [-value for value in margin], total, rng)
    _couple_side(home, margin, total, rng)


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 8 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx < 1e-9 or dy < 1e-9:
        return None
    return num / (dx * dy)


def _side_corr(side: dict, margin: list[float]) -> dict[str, float]:
    found = {}
    qb = side.get("qb")
    wrs, tes, rbs = _roles(side)
    if qb is not None and wrs:
        found["qb_wr1_yds"] = _pearson(qb["box"]["pyd"], wrs[0]["box"]["cyd"])
        found["qb_wr1_rec"] = _pearson(qb["box"]["pyd"], wrs[0]["box"]["rec"])
        found["same_rec_yds"] = _pearson(wrs[0]["box"]["rec"], wrs[0]["box"]["cyd"])
    if qb is not None and len(wrs) > 1:
        found["qb_wr2_yds"] = _pearson(qb["box"]["pyd"], wrs[1]["box"]["cyd"])
        found["qb_wr2_rec"] = _pearson(qb["box"]["pyd"], wrs[1]["box"]["rec"])
        found["wr_wr_yds"] = _pearson(wrs[0]["box"]["cyd"], wrs[1]["box"]["cyd"])
        found["wr_wr_rec"] = _pearson(wrs[0]["box"]["rec"], wrs[1]["box"]["rec"])
    if qb is not None and tes:
        found["qb_te_yds"] = _pearson(qb["box"]["pyd"], tes[0]["box"]["cyd"])
        found["qb_te_rec"] = _pearson(qb["box"]["pyd"], tes[0]["box"]["rec"])
    if qb is not None and rbs:
        found["qb_rb_rush"] = _pearson(qb["box"]["pyd"], rbs[0]["box"]["ryd"])
        found["rb_margin"] = _pearson(rbs[0]["box"]["ryd"], margin)
    if qb is not None:
        found["qb_margin"] = _pearson(qb["box"]["pyd"], margin)
    return {key: value for key, value in found.items() if value is not None}


def _measured_corr(away: dict, home: dict, score_away: list[float], score_home: list[float]) -> dict[str, float]:
    margin = _standard([score_home[index] - score_away[index] for index in range(len(score_away))])
    buckets: dict[str, list[float]] = {}
    for side, own in ((away, [-value for value in margin]), (home, margin)):
        for key, value in _side_corr(side, own).items():
            buckets.setdefault(key, []).append(value)
    away_qb = away.get("qb")
    home_qb = home.get("qb")
    if away_qb is not None and home_qb is not None:
        opp = _pearson(away_qb["box"]["pyd"], home_qb["box"]["pyd"])
        if opp is not None:
            buckets["opp_qb"] = [opp]
    return {key: round(sum(values) / len(values), 3) for key, values in buckets.items() if values}


def _add_gadget_carries(players: list[dict], rng, trials: int) -> None:
    """Season rush rate for receivers, drawn on top of the RB carry pool."""
    for player in players:
        rate = float(player.get("_gadget") or 0.0)
        if rate <= 0:
            continue
        ypc = float(player.get("_ypc") or player.get("ypc") or 4.2)
        box = player["box"]
        for trial in range(trials):
            count = _poisson(rng, rate)
            for _draw in range(count):
                box["car"][trial] += 1.0
                box["ryd"][trial] += _lognorm(rng, max(2.5, ypc))


def _shrink_touchdowns(players: list[dict], rng) -> None:
    """Pull each priced player's anytime rate 58 percent of the way to the no-vig book."""
    for player in players:
        market = player.get("bookTd")
        if market is None:
            continue
        rtd = player["box"]["rtd"]
        ctd = player["box"]["ctd"]
        scored = [index for index, rush in enumerate(rtd) if rush + ctd[index] >= 1]
        model = len(scored) / len(rtd) if rtd else 0.0
        target = _clamp(0.42 * model + 0.58 * float(market), 0.0, 0.85)
        if model <= 0 or abs(target - model) < 0.015:
            continue
        if target < model:
            keep = target / model
            for index in scored:
                if rng() > keep:
                    if rtd[index] >= ctd[index]:
                        rtd[index] = 0.0
                    else:
                        ctd[index] = 0.0
            continue
        quiet = [index for index in range(len(rtd)) if rtd[index] + ctd[index] < 1]
        if not quiet:
            continue
        rate = min(1.0, (target - model) / (len(quiet) / len(rtd)))
        for index in quiet:
            if rng() < rate:
                if player.get("pos") == "RB":
                    rtd[index] = 1.0
                else:
                    ctd[index] = 1.0


def _concentrate(players: list[dict]) -> None:
    """Keep the skill rotation. Bench players do not get a floor share."""
    windows = {"WR": 4, "TE": 2, "RB": 3, "QB": 2}
    for pos, keep in windows.items():
        group = sorted([player for player in players if player["pos"] == pos], key=lambda player: player["depth"])
        active = [player for player in group if player["status"] != "out"]
        for player in active[keep:]:
            if pos == "WR" and player.get("kept_extra"):
                continue  # ESPN-active WR kept past the 4-WR cut keeps his own route/target share
            player["route_pct"] = 0.0
            player["tprr"] = 0.0
            player["target"] = 0.0
            if pos != "QB":
                player["carry"] = 0.0 if pos != "RB" or player["depth"] >= 3 else player.get("carry") or 0.0
            if pos == "RB" and active.index(player) >= 3:
                player["carry"] = 0.0
        for player in active[keep:]:
            if pos == "RB":
                player["carry"] = 0.0


def _shape_carries(players: list[dict]) -> None:
    """Cap the lead back. Receiver rushes stay on their own season rate."""
    from hub.nfl_sim import park_skill_carries
    park_skill_carries(players)
    backs = [player for player in players if player["pos"] == "RB" and player["status"] != "out"]
    backs.sort(key=lambda player: player["depth"])
    if not backs:
        return
    if sum(player["_carry"] for player in backs) <= 0:
        backs[0]["_carry"] = 0.68
    for quarterback in players:
        if quarterback["pos"] == "QB":
            quarterback["_carry"] = 0.0
    from hub.nfl_sim import cap_rush_share, apply_qb_rush
    cap_rush_share(players)
    apply_qb_rush(players)


def _lift_alpha(catchers: list[dict]) -> None:
    total = sum(player["_weight"] for player in catchers)
    if total <= 0:
        return
    for player in catchers:
        if player["pos"] != "WR" or player["depth"] != 0 or float(player.get("route_pct") or 0) < 0.85:
            continue
        share = player["_weight"] / total
        target = min(0.32, max(0.26, share))
        others = total - player["_weight"]
        if others <= 0 or target >= 0.95:
            continue
        player["_weight"] = target * others / (1.0 - target)
        total = others + player["_weight"]


def _promote(players: list[dict]) -> None:
    for pos in ("QB", "RB", "WR", "TE"):
        group = [player for player in players if player["pos"] == pos]
        active = [player for player in group if player["status"] != "out"]
        if not active:
            continue
        for key, cap in (("carry", 0.72), ("target", 0.45), ("route_pct", 0.96)):
            pool = sum(float(player.get(key) or 0.0) for player in group)
            if pool <= 0:
                continue
            weights = [max(float(player.get(key) or 0.0), 0.01) for player in active]
            total = sum(weights)
            raw = [pool * weight / total for weight in weights]
            for _ in range(3):
                overflow = 0.0
                room = []
                for index, value in enumerate(raw):
                    if value > cap:
                        overflow += value - cap
                        raw[index] = cap
                    else:
                        room.append(index)
                if overflow <= 0 or not room:
                    break
                room_sum = sum(raw[index] for index in room) or 1.0
                for index in room:
                    raw[index] += overflow * raw[index] / room_sum
            for index, player in enumerate(active):
                player[key] = raw[index]


def _unit(players: list[dict], key: str, count: int, fallback):
    live = [player for player in players if not _is_out(player) and player.get(key) is not None]
    live.sort(key=lambda player: player.get("depth") if player.get("depth") is not None else 99)
    live = live[:count]
    if not live:
        return None if fallback is None else float(fallback)
    return sum(float(player[key]) for player in live) / len(live)


_BOX = {
    "pass_yds": "pyd",
    "pass_td": "ptd",
    "completions": "comp",
    "pass_att": "att",
    "interceptions": "int",
    "rush_yds": "ryd",
    "rush_att": "car",
    "rush_td": "rtd",
    "receptions": "rec",
    "rec_yds": "cyd",
    "rec_td": "ctd",
}


def _leg_hits(away: dict, home: dict, legs: list[dict], trials: int) -> tuple[dict[str, int], dict[str, list[float]]]:
    """Bitset and raw values per leg. Same index is the same simulated game. A missing player is omitted."""
    by_team = {}
    for side in (away, home):
        team = side.get("team")
        for player in side.get("players") or []:
            by_team[(team, player.get("name"))] = player
    hits = {}
    values_out = {}
    for leg in legs:
        player = by_team.get((leg.get("team"), leg.get("name") or leg.get("player")))
        if player is None:
            continue
        box = player.get("box") or {}
        stat = leg.get("stat")
        side = leg.get("side") or "over"
        line = float(leg.get("line") or 0.5)
        bits = 0
        series = []
        for index in range(trials):
            if stat == "anytime_td":
                value = float((box.get("rtd") or [0.0] * trials)[index]) + float((box.get("ctd") or [0.0] * trials)[index])
                won = value >= 1.0
            else:
                key = _BOX.get(stat)
                if key is None or key not in box:
                    value = 0.0
                    won = False
                else:
                    value = float(box[key][index])
                    won = value < line if side == "under" else value > line
            series.append(value)
            if won:
                bits |= 1 << index
        hits[leg["id"]] = bits
        values_out[leg["id"]] = series
    return hits, values_out


def _pack(side: dict, score: list[float], team_pass: list[float], team_rush: list[float]) -> dict:
    def pack_player(player: dict) -> dict:
        box = player["box"]
        anytime = [1.0 if box["rtd"][i] + box["ctd"][i] >= 1 else 0.0 for i in range(len(score))]
        return {
            "name": player["name"],
            "pos": player["pos"],
            "depth": player["depth"],
            "comp": _mean(box["comp"]),
            "att": _mean(box["att"]),
            "passYds": _mean(box["pyd"]),
            "passTd": _mean(box["ptd"]),
            "int": _mean(box["int"]),
            "carries": _mean(box["car"]),
            "rushYds": _mean(box["ryd"]),
            "rushTd": _mean(box["rtd"]),
            "targets": _mean(box["tgt"]),
            "rec": _mean(box["rec"]),
            "recYds": _mean(box["cyd"]),
            "recTd": _mean(box["ctd"]),
            "anytime": _mean(anytime),
            "q": {
                "pass_yds": _curve(box["pyd"]),
                "pass_td": _curve(box["ptd"]),
                "completions": _curve(box["comp"]),
                "pass_att": _curve(box["att"]),
                "interceptions": _curve(box["int"]),
                "rush_yds": _curve(box["ryd"]),
                "rush_att": _curve(box["car"]),
                "rush_td": _curve(box["rtd"]),
                "rec_yds": _curve(box["cyd"]),
                "rec_td": _curve(box["ctd"]),
                "receptions": _curve(box["rec"]),
                "rush_rec_yds": _curve([box["ryd"][i] + box["cyd"][i] for i in range(len(score))]),
                "anytime_td": _curve(anytime),
            },
            "splits": player.get("splits"),
            "role": player.get("role"),
            "slot_rate": player.get("slot_rate"),
            "adot": player.get("adot"),
            "usage_flag": player.get("usage_flag"),
            "usage_reason": player.get("usage_reason"),
            "usage_cap": player.get("usage_cap"),
            "role_carries": player.get("role_carries"),
            "role_targets": player.get("role_targets"),
            "role_n": player.get("role_n"),
        }
    return {
        "score": _mean(score),
        "passYds": _mean(team_pass),
        "rushYds": sum(_mean(player["box"]["ryd"]) for player in side["players"]),
        "players": [pack_player(player) for player in side["players"]],
    }


def _mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _curve(values: list[float]) -> list[float]:
    ordered = sorted(values)
    if not ordered:
        return [0.0] * 101
    last = len(ordered) - 1
    return [round(ordered[min(last, max(0, round(step / 100 * last)))], 2) for step in range(101)]


def _pick(rng, players: list[dict], key: str) -> dict:
    total = sum(max(player[key], 0.001) for player in players)
    mark = rng() * total
    for player in players:
        mark -= max(player[key], 0.001)
        if mark <= 0:
            return player
    return players[-1]


def _lognorm(rng, mean: float) -> float:
    target = mean / YARD_MEAN_FIX
    mu = math.log(target) - 0.5 * YARD_SIGMA * YARD_SIGMA
    u1 = max(rng(), 1e-12)
    u2 = rng()
    z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
    yards = math.exp(mu + YARD_SIGMA * z)
    if rng() < EXPLOSIVE_P:
        yards *= EXPLOSIVE_MULT
    return yards


def _negbin(rng, mean: float) -> int:
    scale = mean / 4.0
    gamma = 0.0
    for _ in range(4):
        gamma += -math.log(max(rng(), 1e-12)) * scale
    return _poisson(rng, gamma)


def _poisson(rng, mean: float) -> int:
    if mean <= 0:
        return 0
    limit = math.exp(-mean)
    count = 0
    product = 1.0
    while product > limit and count < 40:
        count += 1
        product *= rng()
    return count - 1


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _u32(value: int) -> int:
    return value & 0xFFFFFFFF


def _i32(value: int) -> int:
    value &= 0xFFFFFFFF
    if value >= 0x80000000:
        return value - 0x100000000
    return value


def mulberry32(seed: int):
    state = _i32(int(seed))

    def rng() -> float:
        nonlocal state
        state = _i32(state + 0x6D2B79F5)
        mixed = _i32(_imul(state ^ _u32(state) >> 15, _i32(1 | state)))
        mixed = _i32(_i32(mixed + _imul(mixed ^ (_u32(mixed) >> 7), _i32(61 | mixed))) ^ mixed)
        return (_u32(mixed) ^ (_u32(mixed) >> 14)) / 4294967296

    return rng


def _imul(left: int, right: int) -> int:
    return _i32(_i32(left) * _i32(right))
