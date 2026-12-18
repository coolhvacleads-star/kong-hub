"""Cap a player who is projected way above his recent role, and hand the leftover work to teammates.

A 'high' flag used to be display-only. When a back or receiver is over 160% of his
last 2–3 active games (weighted toward the latest, and pulled toward the snap-share
trend), carries and targets are capped to that role. Excess stays on the team.
New-club games only: a mid-season arrival is judged on the new team, not the old one.

Exception: if a teammate at that role is out, the last-3 "role" is a backup workload.
Do not cap the replacements back to that backup rate — vacated carries and targets
would vanish and the team total would collapse.
"""

from __future__ import annotations

HIGH = 1.60
WEIGHTS = (4.0, 2.0, 1.0)  # newest, previous, one more
SNAP_LO, SNAP_HI = 0.55, 1.20

from hub.line_grades import _canon


def _num(value, default=0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default



def last_n_carry_max(player: dict) -> float:
    games = player.get("role_log") or []
    return max((_num(game.get("carries")) for game in games), default=0.0)


def clamp_depth_trial(players: list[dict], trial: int) -> None:
    """Hard-cap a depth back's realized carries in one trial at his last-N max."""
    for player in players or []:
        if player.get("pos") != "RB":
            continue
        cap = depth_carry_cap(player)
        if cap is None:
            continue
        box = player.get("box") or {}
        cars = box.get("car")
        if cars is None:
            continue
        try:
            car = float(cars[trial])
        except (IndexError, TypeError, ValueError):
            continue
        if car > cap and car > 0:
            ryd = box.get("ryd")
            if ryd is not None:
                ryd[trial] = float(ryd[trial]) * (cap / car)
            cars[trial] = cap


def clamp_depth_carries(players: list[dict]) -> None:
    """Re-apply last-N caps after script/weather multipliers bump _gadget."""
    for player in players or []:
        if player.get("pos") != "RB" or player.get("status") == "out":
            continue
        cap = depth_carry_cap(player)
        if cap is None:
            continue
        if _num(player.get("_gadget")) > cap:
            player["_gadget"] = cap


def depth_carry_cap(player: dict) -> float | None:
    """RB2/RB3 cannot be handed leftover workhorse carries past their recent max."""
    try:
        depth = int(player.get("depth") or 0)
    except (TypeError, ValueError):
        depth = 0
    recent_max = last_n_carry_max(player)
    role = _num(player.get("role_carries"))
    pg = _num(player.get("rush_recent") or player.get("rush_pg"))
    if depth >= 2:
        return recent_max if recent_max > 0 else min(3.0, max(role, pg, 0.0))
    if depth == 1:
        cap = max(recent_max, role, pg)
        return cap if cap > 0 else None
    return None


def _snap(value) -> float | None:
    try:
        if value is None or value == "":
            return None
        pct = float(value)
    except (TypeError, ValueError):
        return None
    if pct > 1.5:
        pct /= 100.0
    if pct < 0:
        return None
    return min(pct, 1.0)


def _blend(values: list[float], weights=WEIGHTS) -> float:
    usable = [float(v) for v in values if v is not None]
    if not usable:
        return 0.0
    w = list(weights[: len(usable)])
    total = sum(w) or 1.0
    return sum(v * k for v, k in zip(usable, w)) / total


def _snap_scale(snaps: list[float | None]) -> float:
    found = [s for s in snaps if s is not None]
    if not found:
        return 1.0
    latest = found[0]
    mean = sum(found) / len(found)
    if mean <= 0.04:
        return 1.0
    return max(SNAP_LO, min(SNAP_HI, 0.65 + 0.35 * (latest / mean)))


def club_games(logs: list, snaps: list | None, team: str, season: int, week: int) -> list[dict]:
    """Active games on this club, newest first, capped at three."""
    team = _canon(team)
    here = []
    for row in logs or []:
        if _canon(row.get("team") or "") != team:
            continue
        if int(row.get("season") or 0) != season:
            continue
        wk = int(row.get("week") or 0)
        if wk <= 0 or wk >= week:
            continue
        here.append(row)
    if not here:
        return []
    by_week: dict[int, dict] = {}
    for row in here:
        wk = int(row["week"])
        by_week[wk] = dict(row)
    snap_map = {}
    for row in snaps or []:
        if not isinstance(row, dict):
            continue
        if _canon(row.get("team") or "") not in {"", team} and row.get("team"):
            if _canon(row.get("team")) != team:
                continue
        if int(row.get("season") or 0) not in {0, season}:
            continue
        pct = _snap(row.get("offense_pct") if row.get("offense_pct") is not None else row.get("snap_share"))
        wk = int(row.get("week") or 0)
        if wk and pct is not None:
            snap_map[wk] = pct
    games = []
    for wk in sorted(by_week, reverse=True):
        row = by_week[wk]
        car = _num(row.get("carries"))
        tgt = _num(row.get("targets"))
        rec = _num(row.get("receptions"))
        snaps_n = _num(row.get("snaps"))
        share = _snap(row.get("snap_share")) or snap_map.get(wk)
        if car <= 0 and tgt <= 0 and rec <= 0 and (share or 0) <= 0 and snaps_n <= 0:
            continue
        games.append({"week": wk, "team": team, "carries": car, "targets": tgt, "receptions": rec, "snap": share})
        if len(games) == 3:
            break
    return games


def role_rates(games: list[dict]) -> dict:
    """Weighted recent carries and targets, nudged by the snap-share trend."""
    if not games:
        return {"n": 0, "carries": None, "targets": None, "snap": None}
    scale = _snap_scale([g.get("snap") for g in games])
    carries = round(_blend([g["carries"] for g in games]) * scale, 2)
    targets = round(_blend([g["targets"] for g in games]) * scale, 2)
    snaps = [g.get("snap") for g in games if g.get("snap") is not None]
    return {
        "n": len(games),
        "carries": carries,
        "targets": targets,
        "snap": None if not snaps else round(snaps[0], 3),
        "snap_scale": round(scale, 3),
        "games": games,
    }


def attach_role(player: dict, logs: list, snaps: list | None, team: str, season: int, week: int) -> dict:
    games = club_games(logs, snaps, team, season, week)
    role = role_rates(games)
    player["role_log"] = games
    player["role_carries"] = role["carries"]
    player["role_targets"] = role["targets"]
    player["role_n"] = role["n"]
    if role.get("snap") is not None and player.get("snap_pct") is None:
        player["snap_pct"] = role["snap"]
    return role


def _flagged(projected: float, role: float | None, games: int) -> bool:
    if role is None or games < 2 or role < 0.4:
        return False
    return projected > HIGH * role and projected - role >= 1.0


LOOSE_MULT, LOOSE_ADD = 1.35, 0.6


def _flagged_loose(projected: float, role: float | None, games: int) -> bool:
    if role is None or games < 2:
        return False
    cap = float(role) * LOOSE_MULT + LOOSE_ADD
    return projected > 1.5 * cap and projected - cap >= 1.0


def _weights_for(mates: list[dict], kind: str) -> list[float]:
    out = []
    for player in mates:
        games = player.get("role_log") or []
        snap = _blend([g.get("snap") or 0.0 for g in games]) if games else _num(player.get("snap_pct"))
        touch = _blend([g.get(kind) or 0.0 for g in games]) if games else 0.0
        if touch <= 0:
            touch = _num(player.get("role_carries") if kind == "carries" else player.get("role_targets"))
        if touch <= 0:
            touch = _num(player.get("_gadget") if kind == "carries" else player.get("_weight"))
        out.append(max(0.05, 0.4 * max(snap, 0.0) * 20.0 + 0.6 * max(touch, 0.0)))
    return out


def skill_outs(players: list[dict]) -> list[dict]:
    return [
        p for p in (players or [])
        if p.get("status") == "out" and p.get("pos") in {"RB", "WR", "TE"}
    ]


def vacated_kind(players: list[dict], kind: str) -> bool:
    for player in skill_outs(players):
        if kind == "carries":
            if player.get("pos") != "RB":
                continue
            if _num(player.get("role_carries")) >= 4 or _num(player.get("rush_recent")) >= 5 or _num(player.get("carry")) >= 0.12:
                return True
        elif _num(player.get("role_targets")) >= 4 or _num(player.get("tgt_pg")) >= 4 or _num(player.get("target")) >= 0.12:
            return True
    return False


def apply_high_usage_cap(players: list[dict]) -> list[dict]:
    """Cap flagged players' _gadget (carries) and _weight (targets). Preserve team totals.

    Pass the full side list, including out players, so injury replacements are not
    capped at their backup-role last-3 usage.
    """
    all_players = players or []
    live = [p for p in all_players if p.get("status") != "out"]
    skip_car = vacated_kind(all_players, "carries")
    skip_tgt = vacated_kind(all_players, "targets")
    changes = []

    def cap_group(group: list[dict], field: str, role_key: str, kind: str, ypc_key: str | None) -> None:
        if not group:
            return
        loose = (kind == "carries" and skip_car) or (kind == "targets" and skip_tgt)
        before = {id(p): _num(p.get(field)) for p in group}
        cuts = []
        for player in group:
            role = player.get(role_key)
            proj = before[id(player)]
            n = int(player.get("role_n") or len(player.get("role_log") or []))
            if loose:
                # A teammate is out, so extra work is real. But a part-timer still can't jump past his own role
                # by more than a share of it: Ridley (1.1 targets, 35% snaps) does not become a 5-target WR.
                snap = player.get("snap_pct_l3") if player.get("snap_pct_l3") is not None else player.get("snap_pct")
                snap = _snap(snap)
                if snap is None or snap >= 0.55 or not _flagged_loose(proj, role, n):
                    continue  # full-time players keep their vacated work; only part-timers are held to role
                cap = max(0.0, float(role)) * LOOSE_MULT + LOOSE_ADD
            elif not _flagged(proj, role, n):
                continue
            else:
                cap = max(0.0, float(role))
            excess = proj - cap
            player[field] = cap
            if ypc_key and cap > 0 and player.get(ypc_key):
                pass  # yards follow carries * ypc later
            player["usage_flag"] = "high"
            player["usage_reason"] = "above 160% of the last 3 active games"
            cap_info = dict(player.get("usage_cap") or {})
            cap_info[kind] = {"before": round(proj, 2), "after": round(cap, 2), "role": round(float(role), 2)}
            player["usage_cap"] = cap_info
            cuts.append((player, excess))
        if not cuts:
            return
        pool = sum(x[1] for x in cuts)
        receivers = [p for p in group if id(p) not in {id(c[0]) for c in cuts}]
        if not receivers:
            # nobody else: put it back on the least-flagged cut so the team total holds
            for player, excess in cuts:
                player[field] = before[id(player)]
                player.pop("usage_cap", None)
            return
        # Depth backs only take leftovers up to their recent-max cap. Unused
        # excess stays vacant — do not dump a workhorse's leftover on the RB3.
        weights = _weights_for(receivers, kind)
        total_w = sum(weights) or 1.0
        leftover = pool
        if kind == "carries":
            for player, weight in zip(receivers, weights):
                share = pool * weight / total_w
                cap = depth_carry_cap(player)
                room = share if cap is None else max(0.0, cap - _num(player.get(field)))
                take = min(share, room)
                player[field] = _num(player.get(field)) + take
                leftover -= take
        else:
            for player, weight in zip(receivers, weights):
                player[field] = _num(player.get(field)) + pool * weight / total_w
                leftover = 0.0
        for player, excess in cuts:
            slot = (player.get("usage_cap") or {}).get(kind) or {}
            slot["redistributed"] = round(excess, 2)
            changes.append({"player": player.get("name"), "team": player.get("team"), "kind": kind, **slot})

    backs = [p for p in live if p.get("pos") == "RB"]
    skill = [p for p in live if p.get("pos") in {"RB", "WR", "TE"}]
    cap_group(backs, "_gadget", "role_carries", "carries", "_ypc")
    cap_group(skill, "_weight", "role_targets", "targets", None)
    for player in live:
        if player.get("usage_cap"):
            cap = player["usage_cap"]
            if "carries" in cap:
                player["rush_recent"] = cap["carries"]["after"]
                player["rush_pg"] = cap["carries"]["after"]
            if "targets" in cap:
                if player.get("tgt_pg") is not None:
                    player.setdefault("tgt_pg_season", float(player["tgt_pg"]))
                player["tgt_pg"] = cap["targets"]["after"]
    return changes


def script_mults(margin, favored_by=None, *, residual: bool = False) -> tuple[float, float, float]:
    """Pass, rush, and RB-target multipliers. margin and favored_by are from this team's view (positive = leading / favored).

    Caps keep one game from turning into an all-pass or all-run script.
    residual=True returns realized / expected so a Vegas baseline is not applied twice.
    """

    def raw(score) -> tuple[float, float, float]:
        if score is None:
            return (1.0, 1.0, 1.0)
        trail = max(-16.0, min(16.0, -float(score)))
        pass_m = 1.0 + trail * 0.009
        pass_m = max(0.88, min(1.16, pass_m))
        rush_m = max(0.80, min(1.12, 2.0 - pass_m))
        rb_tgt = max(1.0, min(1.18, 1.0 + max(0.0, pass_m - 1.0) * 1.3))
        return (pass_m, rush_m, rb_tgt)

    realized = raw(margin)
    if not residual:
        return realized
    expected = raw(favored_by)
    return (
        max(0.90, min(1.12, realized[0] / expected[0])),
        max(0.86, min(1.10, realized[1] / expected[1])),
        max(0.90, min(1.18, realized[2] / expected[2])),
    )


def apply_script_means(players: list[dict], qb: dict | None, favored_by) -> dict:
    """Shift calibrated means for the expected script from the Vegas spread."""
    pass_m, rush_m, rb_tgt = script_mults(favored_by, residual=False)
    if abs(pass_m - 1.0) < 0.004 and abs(rush_m - 1.0) < 0.004:
        return {"pass": 1.0, "rush": 1.0, "rb_targets": 1.0, "applied": False}
    if qb is not None:
        if qb.get("_cal_att") is not None:
            qb["_cal_att"] = max(24.0, min(42.0, float(qb["_cal_att"]) * pass_m))
        if qb.get("_cal_comp") is not None:
            qb["_cal_comp"] = float(qb["_cal_comp"]) * pass_m
        if qb.get("_cal_pyd") is not None:
            qb["_cal_pyd"] = float(qb["_cal_pyd"]) * pass_m
        if qb.get("_cal_ptd") is not None:
            qb["_cal_ptd"] = float(qb["_cal_ptd"]) * (0.5 + 0.5 * pass_m)
    for player in players:
        pos = player.get("pos")
        if pos == "RB":
            if player.get("_gadget"):
                player["_gadget"] = float(player["_gadget"]) * rush_m
            if player.get("_cal_rec") is not None:
                player["_cal_rec"] = float(player["_cal_rec"]) * rb_tgt
            if player.get("_cal_yds") is not None:
                player["_cal_yds"] = float(player["_cal_yds"]) * rb_tgt
            if player.get("_weight"):
                player["_weight"] = float(player["_weight"]) * rb_tgt
        elif pos in {"WR", "TE"}:
            if player.get("_cal_rec") is not None:
                player["_cal_rec"] = float(player["_cal_rec"]) * pass_m
            if player.get("_cal_yds") is not None:
                player["_cal_yds"] = float(player["_cal_yds"]) * pass_m
            if player.get("_weight"):
                player["_weight"] = float(player["_weight"]) * pass_m
    return {"pass": round(pass_m, 3), "rush": round(rush_m, 3), "rb_targets": round(rb_tgt, 3), "applied": True, "favored_by": favored_by}


def apply_script_trial(players: list[dict], qb: dict | None, trial: int, margin, favored_by) -> None:
    """Per-draw residual around the Vegas baseline, using this trial's score margin."""
    pass_m, rush_m, rb_tgt = script_mults(margin, favored_by, residual=True)
    if abs(pass_m - 1.0) < 0.004 and abs(rush_m - 1.0) < 0.004 and abs(rb_tgt - 1.0) < 0.004:
        return

    def scale(box, keys, mult):
        if not box:
            return
        for key in keys:
            series = box.get(key)
            if series:
                series[trial] = float(series[trial]) * mult

    if qb is not None:
        scale(qb.get("box"), ("att", "comp", "pyd", "ptd"), pass_m)
    for player in players:
        box = player.get("box")
        pos = player.get("pos")
        if pos == "RB":
            scale(box, ("car", "ryd", "rtd"), rush_m)
            scale(box, ("tgt", "rec", "cyd", "ctd"), rb_tgt)
        elif pos in {"WR", "TE"}:
            scale(box, ("tgt", "rec", "cyd", "ctd"), pass_m)


def apply_env_means(players: list[dict], qb: dict | None, env: dict) -> dict:
    """Apply weather efficiency (YPA, catch rate, deep ball, passing TDs).

    Attempt and carry volume is handled later by apply_weather_volume so lost
    dropbacks actually move onto the ground game.
    """
    boost = float(env.get("pass_boost") or 1.0)
    comp_pen = float(env.get("comp_pen") or 0.0)
    deep = 1.0 - min(0.10, max(0.0, (1.0 - boost) * 0.5 + comp_pen * 0.4))
    rec_m = 1.0 - min(0.06, max(0.0, comp_pen * 0.6))
    if qb is not None:
        if qb.get("_cal_comp") is not None:
            qb["_cal_comp"] = float(qb["_cal_comp"]) * rec_m
        if qb.get("_cal_pyd") is not None:
            qb["_cal_pyd"] = float(qb["_cal_pyd"]) * boost * deep
        if qb.get("_cal_ptd") is not None:
            qb["_cal_ptd"] = float(qb["_cal_ptd"]) * boost
        if qb.get("_ypa_abs") is not None:
            qb["_ypa_abs"] = float(qb["_ypa_abs"]) * boost * deep
    for player in players:
        adot = _num(player.get("adot"), 10.0)
        extra = 1.0 - min(0.10, max(0.0, (adot - 8.0) / 20.0) * max(0.0, 1.0 - deep) * 2.0)
        if player.get("_cal_yds") is not None:
            player["_cal_yds"] = float(player["_cal_yds"]) * boost * extra
        if player.get("_cal_rec") is not None:
            player["_cal_rec"] = float(player["_cal_rec"]) * rec_m
    att_m = float(env.get("att_m") or 1.0)
    return {"pass_boost": round(boost, 3), "deep": round(deep, 3), "comp_pen": round(comp_pen, 3), "run_nudge": round(float(env.get("run_nudge") or 0.0), 3), "att": round(att_m, 3), "rec": round(rec_m, 3)}


def _team_rush_volume(players: list[dict], qb: dict | None) -> float:
    rush = 0.0
    for player in players or []:
        if str(player.get("status") or "") == "out":
            continue
        if player.get("pos") == "RB":
            rush += float(player.get("_gadget") or 0.0)
        elif player.get("pos") == "QB" and (player.get("_qbStarter") or player is qb):
            rush += float(player.get("_gadget") or 0.0)
    return rush


def apply_weather_volume(players: list[dict], qb: dict | None, env: dict) -> float:
    """Cut pass attempts for wind/rain and shift the lost dropbacks to rushes."""
    if not env or env.get("indoor"):
        return 0.0
    att_m = float(env["att_m"]) if env.get("att_m") is not None else 1.0
    pace_m = float(env["pace_m"]) if env.get("pace_m") is not None else 1.0
    if abs(1.0 - att_m) < 0.004 and abs(1.0 - pace_m) < 0.002:
        return 0.0
    att_before = float(qb["_cal_att"]) if qb is not None and qb.get("_cal_att") is not None else 0.0
    rush_before = _team_rush_volume(players, qb)
    if qb is not None:
        if qb.get("_cal_att") is not None:
            qb["_cal_att"] = max(18.0, min(42.0, float(qb["_cal_att"]) * att_m))
        if qb.get("_cal_comp") is not None:
            qb["_cal_comp"] = float(qb["_cal_comp"]) * att_m
        if qb.get("_cal_pyd") is not None:
            qb["_cal_pyd"] = float(qb["_cal_pyd"]) * att_m
        if qb.get("_cal_ptd") is not None:
            qb["_cal_ptd"] = float(qb["_cal_ptd"]) * att_m
    att_after = float(qb["_cal_att"]) if qb is not None and qb.get("_cal_att") is not None else att_before * att_m
    total_after = (att_before + rush_before) * pace_m
    rush_after = max(0.0, total_after - att_after)
    rush_add = rush_after - rush_before
    backs = [p for p in (players or []) if p.get("pos") == "RB" and str(p.get("status") or "") != "out"]
    rb_before = sum(float(p.get("_gadget") or 0.0) for p in backs)
    if backs and abs(rush_add) >= 0.05:
        basis = rb_before if rb_before > 0.2 else float(len(backs))
        for player in backs:
            share = (float(player.get("_gadget") or 0.0) / basis) if rb_before > 0.2 else 1.0 / len(backs)
            player["_gadget"] = max(0.0, float(player.get("_gadget") or 0.0) + rush_add * share)
        qb_rush = rush_before - rb_before
        rb_now = sum(float(p.get("_gadget") or 0.0) for p in backs)
        if rb_now + qb_rush > 34 and rb_now > 0:
            scale = max(0.05, (34.0 - qb_rush) / rb_now)
            for player in backs:
                player["_gadget"] = float(player["_gadget"]) * scale
    return _team_rush_volume(players, qb) - rush_before


def attach_usage_actual(players: list[dict], weeks: dict, team: str, season: int, week: int) -> None:
    """Stamp 2026 season and last-3 carry/target shares. Never raises."""
    try:
        _stamp_usage_actual(players, weeks, team, season, week)
    except Exception as exc:
        print(f"usage_actual skipped: {type(exc).__name__}: {exc}")


def _stamp_usage_actual(players: list[dict], weeks: dict, team: str, season: int, week: int) -> None:
    from collections import defaultdict
    team_week = defaultdict(lambda: {"car": 0.0, "tgt": 0.0})
    player_week = defaultdict(lambda: defaultdict(lambda: {"car": 0.0, "tgt": 0.0}))
    for logs in (weeks or {}).values():
        for row in logs or []:
            if int(row.get("season") or 0) != season:
                continue
            if (row.get("team") or "") != team:
                continue
            wk = int(row.get("week") or 0)
            if not (0 < wk < week):
                continue
            car = float(row.get("carries") or 0)
            tgt = float(row.get("targets") or 0)
            team_week[wk]["car"] += car
            team_week[wk]["tgt"] += tgt
            key = normalize(row.get("player_name") or row.get("name") or "")
            if key:
                player_week[key][wk]["car"] += car
                player_week[key][wk]["tgt"] += tgt
    if not team_week:
        return
    ordered = sorted(team_week)
    last3 = set(ordered[-3:])
    sea_car = sum(row["car"] for row in team_week.values())
    sea_tgt = sum(row["tgt"] for row in team_week.values())
    l3_car = sum(team_week[wk]["car"] for wk in last3)
    l3_tgt = sum(team_week[wk]["tgt"] for wk in last3)
    def pct(part, whole):
        if not whole:
            return 0.0
        return round(100.0 * part / whole, 1)
    for player in players:
        if (player.get("pos") or "") == "QB":
            continue
        key = normalize(player.get("name") or "")
        rows = player_week.get(key) or {}
        # Fall back to this player's already-attached role_log if the week index missed him.
        if not rows and player.get("role_log"):
            for game in player["role_log"]:
                wk = int(game.get("week") or 0)
                rows[wk] = {"car": float(game.get("carries") or 0), "tgt": float(game.get("targets") or 0)}
        player["usage_actual"] = {
            "car_share": pct(sum(row["car"] for row in rows.values()), sea_car),
            "tgt_share": pct(sum(row["tgt"] for row in rows.values()), sea_tgt),
            "l3_car_share": pct(sum(rows[wk]["car"] for wk in last3 if wk in rows), l3_car),
            "l3_tgt_share": pct(sum(rows[wk]["tgt"] for wk in last3 if wk in rows), l3_tgt),
            "games": len(rows),
            "l3_games": sum(1 for wk in last3 if wk in rows),
        }


def normalize(name: str) -> str:
    from hub.nfl_roster import normalize_person
    return normalize_person(name)
