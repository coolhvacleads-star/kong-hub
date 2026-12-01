"""Snap-based volume: clean short games, then scale each sim draw to snaps played."""

from __future__ import annotations

INJURY_P = {"QB": 0.04, "RB": 0.045, "WR": 0.03, "TE": 0.03}
SHORT_SHARE = 0.60


def snap_pct(value) -> float | None:
    """nflverse offense_pct is usually 0-1; some loaders send 0-100."""
    if value is None:
        return None
    try:
        pct = float(value)
    except (TypeError, ValueError):
        return None
    if pct > 1.5:
        pct = pct / 100.0
    if pct < 0:
        return None
    return min(pct, 1.0)


def typical_snap(rows: list | None, *, fallback: float | None = None) -> float | None:
    """Median offensive snap share from the player's own games."""
    pcts = []
    for row in rows or []:
        pct = snap_pct(row.get("offense_pct") if isinstance(row, dict) else row)
        if pct is not None and pct > 0:
            pcts.append(pct)
    if not pcts:
        return fallback
    pcts.sort()
    return pcts[len(pcts) // 2]


def short_game(pct: float | None, typical: float | None) -> bool:
    if pct is None or typical is None or typical <= 0:
        return False
    return pct < SHORT_SHARE * typical


def game_weight(stat: float, pct: float | None, typical: float | None) -> tuple[float, float]:
    """Down-weight or convert a short game to a full-game equivalent."""
    if not short_game(pct, typical):
        return 1.0, float(stat)
    scale = typical / max(float(pct), 0.08 * max(float(typical), 0.2))
    weight = max(0.25, float(pct) / float(typical))
    return weight, float(stat) * scale


def snap_index(rows: list | None) -> dict[tuple, float]:
    found = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        week = int(row.get("week") or 0)
        season = int(row.get("season") or 0)
        pct = snap_pct(row.get("offense_pct"))
        if week and pct is not None:
            found[(season, week)] = pct
    return found


def injury_p(pos: str | None) -> float:
    return INJURY_P.get((pos or "").upper(), 0.0)


def blowout_keep(margin, spread, total, rng) -> float:
    """Q4 starter pull. margin is this team's points minus the opponent's."""
    if margin is None or float(margin) < 21:
        return 1.0
    extra = min(1.0, (float(margin) - 21.0) / 14.0)
    prob = 0.25 + 0.55 * extra
    if spread is not None and float(spread) >= 6:
        # Already favored and now winning big: more likely to empty the bench.
        prob += 0.15
    if total is not None and float(total) >= 51:
        prob += 0.05
    if rng() < min(0.92, prob):
        return 0.72 + 0.12 * rng()
    return 1.0


def expected_frac(pos: str | None, favored_by, total) -> float:
    """E[snap scale] so calibrated means stay in place after exits."""
    p = injury_p(pos)
    e_inj = 1.0 - 0.5 * p
    p_blow = 0.08
    if favored_by is not None and float(favored_by) >= 6:
        p_blow += 0.07
    if total is not None and float(total) >= 51:
        p_blow += 0.03
    e_blow = 1.0 - p_blow * 0.22
    return max(0.80, e_inj * e_blow)


def draw_frac(player: dict, rng, *, margin, favored_by, total, typical: float | None) -> float:
    """Share of a full-game role played in this draw. 1.0 is a complete game."""
    frac = 1.0
    # Small noise so snap volume is not identical every trial.
    frac *= max(0.88, min(1.0, 1.0 + 0.05 * _gauss(rng)))
    if rng() < injury_p(player.get("pos")):
        frac *= rng()
    frac *= blowout_keep(margin, favored_by, total, rng)
    return max(0.0, min(1.0, frac))


def default_share(player: dict) -> float:
    for key in ("snap_pct", "offense_pct", "route_pct"):
        pct = snap_pct(player.get(key))
        if pct is not None and pct > 0:
            return pct
    depth = int(player.get("depth") or 0)
    pos = (player.get("pos") or "").upper()
    if pos == "QB":
        return 1.0 if depth == 0 else 0.0
    if depth <= 0:
        return 0.92
    if depth == 1:
        return 0.55
    return 0.25


def _gauss(rng) -> float:
    import math
    u1 = max(rng(), 1e-12)
    u2 = rng()
    return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)


def backups(players: list[dict], starter: dict) -> list[dict]:
    pos = starter.get("pos")
    found = []
    for player in players:
        if player is starter or player.get("pos") != pos:
            continue
        if (player.get("status") or "") in {"out", "ir", "IR"}:
            continue
        found.append(player)
    found.sort(key=lambda row: int(row.get("depth") or 8))
    return found


def scale_trial(players: list[dict], fracs: dict, trial: int, *, qb: dict | None, expected: dict | None = None) -> None:
    """Scale this trial's box to snaps played and hand the rest to backups.

    Draws are first lifted by 1/E[frac] so a starter's published mean stays
    calibrated; exits still create a left tail and move leftover work to backups.
    """
    keys_skill = ("rec", "cyd", "tgt", "ctd", "car", "ryd", "rtd")
    keys_qb = ("att", "comp", "pyd", "ptd", "int", "rtd")
    expected = expected or {}
    for player in players:
        e = float(expected.get(id(player), 1.0) or 1.0)
        if e < 0.999:
            box = player.get("box") or {}
            keys = keys_qb if player.get("pos") == "QB" else keys_skill
            for key in keys:
                series = box.get(key)
                if series:
                    series[trial] = float(series[trial]) / e
        frac = fracs.get(id(player), 1.0)
        if frac >= 0.995:
            continue
        lost = 1.0 - frac
        dests = backups(players, player)
        box = player.get("box") or {}
        if player.get("pos") == "QB":
            att = float((box.get("att") or [0])[trial] if box.get("att") else 0.0)
            lost_att = att * lost
            for key in keys_qb:
                series = box.get(key)
                if not series:
                    continue
                series[trial] = float(series[trial]) * frac
            if dests and lost_att > 0:
                backup = dests[0]
                b_box = backup.setdefault("box", {})
                for key in keys_qb:
                    b_box.setdefault(key, [0.0] * len(box.get(key) or [0]))
                comp = min(max(float(backup.get("comp") or 0.60), 0.50), 0.70)
                ypa = min(float(backup.get("ypa") or 6.4), 6.4)
                b_box["att"][trial] = float(b_box.get("att", [0])[trial] if b_box.get("att") else 0) + lost_att
                b_box["comp"][trial] = float(b_box.get("comp", [0])[trial] if b_box.get("comp") else 0) + lost_att * comp
                b_box["pyd"][trial] = float(b_box.get("pyd", [0])[trial] if b_box.get("pyd") else 0) + lost_att * ypa
                b_box["ptd"][trial] = float(b_box.get("ptd", [0])[trial] if b_box.get("ptd") else 0) + lost_att * float(backup.get("ptd") or 0.035)
            continue
        shares = [0.7, 0.3] if len(dests) > 1 else ([1.0] if dests else [])
        for key in keys_skill:
            series = box.get(key)
            if not series:
                continue
            amount = float(series[trial]) * lost
            series[trial] = float(series[trial]) * frac
            for dest, share in zip(dests[:2], shares):
                dest_box = dest.setdefault("box", {})
                dest_box.setdefault(key, [0.0] * len(series))
                dest_box[key][trial] = float(dest_box[key][trial]) + amount * share


# --- Player-relative sanity caps (publish + in-sim) ---

# Floor is the old flat sanity line. Stars scale up from their own tape.
# Absolute ceilings still catch a Durham-style dump (185 rec yds / 36 targets).
FLOOR_CAP = {"rec_yds": 112.0, "rush_yds": 108.0, "rush_att": 23.0, "targets": 14.0}
ABS_CEILING = {"rec_yds": 200.0, "rush_yds": 250.0, "rush_att": 35.0, "targets": 22.0}


def _num(value) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _engine_twin(payload: dict | None, player: dict) -> dict | None:
    if not payload or not player:
        return None
    name = (player.get("name") or "").strip().lower()
    team = player.get("team")
    game_id = player.get("game")
    if not name:
        return None
    for game in payload.get("games") or []:
        if game_id and game.get("id") and game.get("id") != game_id:
            continue
        engine = game.get("engine") or {}
        for side in (engine.get("away"), engine.get("home")):
            if not isinstance(side, dict):
                continue
            if team and side.get("team") and side.get("team") != team:
                continue
            for row in side.get("players") or []:
                if (row.get("name") or "").strip().lower() == name:
                    return row
    return None


def _logs(player: dict) -> list[dict]:
    rows: list[dict] = []
    if not player:
        return rows
    for game in player.get("role_log") or []:
        if isinstance(game, dict):
            rows.append(game)
    splits = player.get("splits") if isinstance(player.get("splits"), dict) else {}
    for key in ("vs_opp", "receiving", "rushing"):
        block = splits.get(key)
        if isinstance(block, dict):
            for game in block.get("log") or []:
                if isinstance(game, dict):
                    rows.append(game)
            inner = block.get("vs_opp")
            if isinstance(inner, dict):
                for game in inner.get("log") or []:
                    if isinstance(game, dict):
                        rows.append(game)
    return rows


def _log_value(row: dict, stat: str) -> float | None:
    if stat == "rec_yds":
        return _num(row.get("yds") if row.get("yds") is not None else row.get("rec_yds") if row.get("rec_yds") is not None else row.get("recYds"))
    if stat == "rush_yds":
        return _num(row.get("rush_yds") if row.get("rush_yds") is not None else row.get("rushYds"))
    if stat == "rush_att":
        return _num(row.get("att") if row.get("att") is not None else row.get("carries") if row.get("carries") is not None else row.get("car"))
    if stat == "targets":
        return _num(row.get("tgt") if row.get("tgt") is not None else row.get("targets"))
    return None


def _season_avg(player: dict, stat: str) -> float | None:
    if stat == "rec_yds":
        return _num(player.get("rec_pg"))
    if stat == "rush_yds":
        return _num(player.get("rush_pg"))
    if stat == "rush_att":
        return _num(player.get("role_carries"))
    if stat == "targets":
        return _num(player.get("tgt_pg")) or _num(player.get("role_targets"))
    return None


def _season_high(player: dict, stat: str) -> float | None:
    highs = [value for value in (_log_value(row, stat) for row in _logs(player)) if value is not None]
    return max(highs) if highs else None


def volume_cap(player: dict, stat: str, *, payload: dict | None = None) -> float:
    """max(old floor, 1.35x season high, 2x season average), then the absolute ceiling."""
    floor = FLOOR_CAP.get(stat, 0.0)
    ceiling = ABS_CEILING.get(stat, floor)
    sources = [player]
    twin = _engine_twin(payload, player) if payload is not None else None
    if twin is not None:
        sources.append(twin)
    rel: list[float] = []
    for src in sources:
        high = _season_high(src, stat)
        avg = _season_avg(src, stat)
        if high is not None and high > 0:
            rel.append(1.35 * high)
        if avg is not None and avg > 0:
            rel.append(2.00 * avg)
    return min(ceiling, max([floor] + rel))


def _stat_value(block: dict) -> float | None:
    q = block.get("q") or []
    if len(q) > 50 and q[50] is not None:
        return _num(q[50])
    return _num(block.get("mean"))


def _scale_block(block: dict, scale: float) -> None:
    if block.get("mean") is not None:
        try:
            block["mean"] = round(float(block["mean"]) * scale, 2)
        except (TypeError, ValueError):
            pass
    q = block.get("q")
    if isinstance(q, list) and q:
        out = []
        for value in q:
            try:
                out.append(round(float(value) * scale, 2))
            except (TypeError, ValueError):
                out.append(value)
        block["q"] = out


def clamp_volume_outliers(payload: dict) -> list[dict]:
    """Scale a projection down to the player cap. Warnings only; never fails the publish."""
    warnings: list[dict] = []
    try:
        for player in payload.get("players") or []:
            stats = player.get("stats") if isinstance(player.get("stats"), dict) else {}
            for stat in ("rush_att", "rush_yds", "rec_yds"):
                block = stats.get(stat)
                if not isinstance(block, dict):
                    continue
                value = _stat_value(block)
                if value is None:
                    continue
                cap = volume_cap(player, stat, payload=payload)
                if value <= cap:
                    continue
                scale = cap / value if value else 1.0
                _scale_block(block, scale)
                row = {
                    "player": player.get("name"),
                    "team": player.get("team"),
                    "stat": stat,
                    "value": round(float(value), 2),
                    "cap": round(float(cap), 2),
                    "clamped_to": round(float(value) * scale, 2),
                    "detail": f"{player.get('name')} {stat} {value:.2f} over {cap:.1f}, clamped",
                }
                warnings.append(row)
                print("volume cap:", row["detail"], flush=True)
            proj = _num(player.get("proj_targets"))
            if proj is not None:
                cap = volume_cap(player, "targets", payload=payload)
                if proj > cap:
                    player["proj_targets"] = round(cap, 2)
                    row = {
                        "player": player.get("name"),
                        "team": player.get("team"),
                        "stat": "targets",
                        "value": round(proj, 2),
                        "cap": round(float(cap), 2),
                        "clamped_to": round(cap, 2),
                        "detail": f"{player.get('name')} targets {proj:.2f} over {cap:.1f}, clamped",
                    }
                    warnings.append(row)
                    print("volume cap:", row["detail"], flush=True)
    except Exception as exc:
        print(f"volume cap clamp skipped: {type(exc).__name__}: {exc}", flush=True)
    return warnings
