"""Player-relative volume caps. Stars can project above a league floor; junk projections are still caught."""

from __future__ import annotations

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
