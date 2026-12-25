"""Drive-level NFL Monte Carlo. 10,000 sims. Outputs stay inside the hub.

Each drive ends in a touchdown, a field goal, or nothing. The live score
changes the next drive's pass rate. Player stats are the team's plays times a
usage share with noise. IR, PUP, out, inactive, and doubtful players are
removed and their shares are redistributed before a row is written.
"""

from __future__ import annotations

import numpy as np

from hub.line_grades import _canon
from hub.nfl_availability import availability_keys, validate_active
from hub.odds import fair_american
from hub.sim_common import N_SIMS, cap_shares, redistribute, score_line
from hub.util import clamp, name_key, snap_name_key, utcnow
from hub.role_cap import depth_carry_cap

N_DRIVES = 24
SHARE_NOISE = 0.12
# Neutral drive rates. 0.211 touchdowns and 0.135 field goals put a zero-EPA
# game near the 2023-2025 league total. The EPA slope is smaller than a raw
# points-per-play translation so one noisy week does not shove the cover
# probability into the tails. These are sim coefficients, not hub/weights.json.
TD_BASE = 0.211
TD_EPA = 0.35
FG_RATE = 0.135


def simulate_game(home: dict, away: dict, *, n_sims: int = N_SIMS, seed: int = 1) -> dict:
    """One game. home and away are feature dicts from prior weeks only."""
    rng = np.random.default_rng(seed)
    sides = (away, home)
    p_td = np.array([
        _drive_td(away.get("off_epa"), home.get("def_epa")),
        _drive_td(home.get("off_epa"), away.get("def_epa")),
    ])
    p_fg = np.array([_drive_fg(side) for side in sides])
    pass_rate = np.array([_pass_rate(side) for side in sides])
    plays_per = np.array([float(side.get("plays_per_drive") or 6.0) for side in sides])
    wind = float(home.get("wind_mph") or away.get("wind_mph") or 0.0)
    dome = bool(home.get("dome") or away.get("dome"))
    altitude = float(home.get("altitude_ft") or away.get("altitude_ft") or 0.0)
    if not dome and altitude >= 3000:
        p_td = np.clip(p_td * (1.0 + min(0.03, 0.01 * (altitude - 3000) / 1000.0)), 0.05, 0.45)
    travel = float(away.get("travel_miles") or 0.0)
    if travel > 1500:
        p_td = p_td.copy()
        p_td[0] = np.clip(p_td[0] * (1.0 - min(0.03, (travel - 1500) / 80000.0)), 0.05, 0.45)
    if not dome and wind > 8:
        p_td = np.clip(p_td * (1.0 - min(0.12, 0.008 * (wind - 8))), 0.05, 0.4)
        pass_rate = np.clip(pass_rate - min(0.06, 0.004 * (wind - 8)), 0.35, 0.75)
    scores = np.zeros((n_sims, 2))
    touchdowns = np.zeros((n_sims, 2))
    pass_plays = np.zeros((n_sims, 2))
    rush_plays = np.zeros((n_sims, 2))
    for drive in range(N_DRIVES):
        side = drive % 2
        diff = scores[:, side] - scores[:, 1 - side]
        rate = np.clip(pass_rate[side] + np.clip(-diff, -14, 14) * 0.004, 0.35, 0.78)
        td_p = np.clip(p_td[side] * (1.0 + np.clip(-diff, -14, 14) * 0.004), 0.05, 0.45)
        draw = rng.random(n_sims)
        td = draw < td_p
        fg = (~td) & (draw < td_p + p_fg[side])
        scores[:, side] += np.where(td, 7.0, np.where(fg, 3.0, 0.0))
        touchdowns[:, side] += td.astype(float)
        nplay = rng.poisson(max(plays_per[side], 1.0), n_sims)
        thrown = rng.binomial(nplay, rate)
        pass_plays[:, side] += thrown
        rush_plays[:, side] += nplay - thrown
    return {
        "scores": scores,
        "pass_plays": pass_plays,
        "rush_plays": rush_plays,
        "home_margin": scores[:, 1] - scores[:, 0],
        "total": scores.sum(axis=1),
        "touchdowns": touchdowns,
    }


def player_lines(team_plays: dict, players: list[dict], *, n_sims: int, seed: int, books: dict | None = None, keep: dict | None = None, capture: bool = False, pass_qb: str | None = None) -> list[dict]:
    """Deal team plays to active players. Blocked players never appear."""
    rng = np.random.default_rng(seed)
    active = [player for player in players if player.get("active") == "ok"]
    if not active:
        return []
    for player in active:
        _apply_tracking(player)
    starter_name = pass_qb
    for player in active:
        if player.get("position") == "QB" and starter_name and not _same_qb(player.get("player_name") or "", starter_name):
            player["carry_share"] = 0.0
        if player.get("position") in {"WR", "TE"}:
            rate = float(player.get("rush_pg") or 0.0)
            player["_gadget"] = min(rate, 1.2) if rate < 0.8 else rate
            player["carry_share"] = 0.0
    widths = [0.35 if player.get("traded") else SHARE_NOISE for player in active]
    target = _noisy_shares(rng, [player["target_share"] for player in active], n_sims, widths)
    carry = _noisy_shares(rng, [player["carry_share"] for player in active], n_sims, widths)
    td_share = _noisy_shares(rng, [player["td_share"] for player in active], n_sims, widths)
    pass_n = team_plays["pass_plays"]
    rush_n = team_plays["rush_plays"]
    # Touchdowns follow red-zone share. About one score per 11 pass plays plus rushes.
    team_td = team_plays.get("touchdowns")
    if team_td is None:
        team_td = rng.poisson(np.clip((pass_n + rush_n) / 18.0, 0.2, 6.0))
    targets = _allocate_matrix(rng, pass_n, target)
    carries = _allocate_matrix(rng, rush_n, carry)
    tds = _allocate_matrix(rng, team_td, td_share)
    rows = []
    for index, player in enumerate(active):
        if player["position"] != "QB" and player["target_share"] < 0.03 and player["carry_share"] < 0.03:
            continue
        tgt = targets[index]
        car = carries[index]
        if player.get("position") in {"WR", "TE"}:
            car = rng.poisson(float(player.get("_gadget") or 0.0), n_sims).astype(float)
        receptions = rng.binomial(tgt.astype(int), clamp(player["catch_rate"], 0.35, 0.85))
        rec_yards = np.clip(rng.normal(receptions * player["ypt"], np.maximum(player["ypt"], 1.0) * np.sqrt(np.maximum(receptions, 1))), 0, None)
        rush_yards = np.clip(rng.normal(car * player["ypc"], np.maximum(player["ypc"], 1.0) * np.sqrt(np.maximum(car, 1))), 0, None)
        score = tds[index]
        if player["position"] == "QB":
            score = rng.binomial(car.astype(int), clamp(player["rush_td_per_carry"], 0.0, 0.2)).astype(float)
            starter = pass_qb is None or _same_qb(player["player_name"], pass_qb)
            if starter:
                completions = rng.binomial(pass_n.astype(int), clamp(player["comp_rate"], 0.45, 0.8))
                pass_yards = np.clip(rng.normal(pass_n * player["ypa"], np.maximum(player["ypa"], 1.0) * np.sqrt(np.maximum(pass_n, 1))), 0, None)
                pass_td = rng.binomial(pass_n.astype(int), clamp(player.get("pass_td_rate") or 0.045, 0.01, 0.12)).astype(float)
                interceptions = rng.binomial(pass_n.astype(int), clamp(player.get("int_rate") or 0.022, 0.005, 0.08)).astype(float)
                rows.append(_emit(player, "pass_yds", pass_yards, books, keep, capture=capture))
                rows.append(_emit(player, "pass_td", pass_td, books, keep, capture=capture))
                rows.append(_emit(player, "completions", completions.astype(float), books, keep, capture=capture))
                rows.append(_emit(player, "pass_att", pass_n.astype(float), books, keep, capture=capture))
                rows.append(_emit(player, "interceptions", interceptions, books, keep, capture=capture))
        rush_td = rng.binomial(car.astype(int), clamp(player.get("rush_td_per_carry") or 0.02, 0.0, 0.25)).astype(float)
        rec_td = np.zeros(n_sims)
        if player["position"] != "QB":
            rec_td = rng.binomial(receptions.astype(int), clamp(player.get("rec_td_rate") or 0.04, 0.0, 0.2)).astype(float)
            score = rush_td + rec_td
        rows.append(_emit(player, "rush_yds", rush_yards, books, keep, capture=capture))
        rows.append(_emit(player, "rush_att", car, books, keep, capture=capture))
        rows.append(_emit(player, "rush_td", rush_td, books, keep, capture=capture))
        if player["position"] != "QB":
            rows.append(_emit(player, "receptions", receptions.astype(float), books, keep, capture=capture))
            rows.append(_emit(player, "rec_yds", rec_yards, books, keep, capture=capture))
            rows.append(_emit(player, "rec_td", rec_td, books, keep, capture=capture))
            rows.append(_emit(player, "rush_rec_yds", rush_yards + rec_yards, books, keep, capture=capture))
        rows.append(_emit(player, "anytime_td", score.astype(float), books, keep, capture=capture, anytime=True))
    return rows


def build_side(prior_team: dict, prior_players: list[dict], blocked: set[str], roster: dict[str, str], *, wind_mph: float | None, dome: bool) -> tuple[dict, list[dict]]:
    """Prior weeks only. Shares of blocked players are given to the active ones."""
    team = {
        "off_epa": prior_team.get("off_epa") or 0.0,
        "def_epa": prior_team.get("def_epa") or 0.0,
        "pass_rate": prior_team.get("pass_rate") or 0.56,
        "proe": prior_team.get("proe") or 0.0,
        "plays_per_drive": prior_team.get("plays_per_drive") or 6.0,
        "wind_mph": wind_mph,
        "dome": dome,
    }
    prepared = []
    for player in prior_players:
        reason = validate_active(player["player_name"], player["team"], blocked, roster.get(name_key(player["player_name"])))
        prepared.append({**player, "active": reason})
    active_keys = {name_key(player["player_name"]) for player in prepared if player["active"] == "ok"}
    targets = redistribute({name_key(player["player_name"]): player["target_share"] for player in prepared}, set(name_key(p["player_name"]) for p in prepared) - active_keys)
    carries = redistribute({name_key(player["player_name"]): player["carry_share"] for player in prepared}, set(name_key(p["player_name"]) for p in prepared) - active_keys)
    tds = redistribute({name_key(player["player_name"]): player["td_share"] for player in prepared}, set(name_key(p["player_name"]) for p in prepared) - active_keys)
    targets = cap_shares(targets)
    carries = cap_shares(carries)
    tds = cap_shares(tds)
    for player in prepared:
        key = name_key(player["player_name"])
        player["target_share"] = targets.get(key, 0.0)
        player["carry_share"] = carries.get(key, 0.0)
        player["td_share"] = tds.get(key, 0.0)
    return team, prepared


def run_week(conn, data_dir, *, season: int, week: int, n_sims: int = N_SIMS) -> dict:
    """Simulate one regular-season week from center rows dated before that week."""
    from hub.nfl_roster import sync as sync_rosters
    sync_rosters(conn, data_dir, season=season, week=week)
    games = conn.execute(
        """
        SELECT * FROM nfl_game_context
         WHERE season=? AND week=? AND source='nflverse'
         ORDER BY gameday, game_key
        """,
        (season, week),
    ).fetchall()
    blocked = _blocked(conn, season, week)
    roster = _roster(conn)
    slate = conn.execute(
        "INSERT INTO nfl_slate (season, week, started_at, n_sims, note) VALUES (?, ?, ?, ?, ?)",
        (season, week, utcnow(), n_sims, "drive sim; inputs are prior weeks only; blocked players removed"),
    )
    slate_id = int(slate.lastrowid)
    written = 0
    for game in games:
        home_feat = _prior_team(conn, season, week, game["home_team"])
        away_feat = _prior_team(conn, season, week, game["away_team"])
        home_feat["wind_mph"] = game["wind_mph"]
        home_feat["dome"] = (game["roof"] or "") in {"dome", "closed"}
        away_feat["wind_mph"] = game["wind_mph"]
        away_feat["dome"] = home_feat["dome"]
        home_players = _rostered_players(conn, season, week, game["home_team"])
        away_players = _rostered_players(conn, season, week, game["away_team"])
        home_side, home_list = build_side(home_feat, home_players, blocked, roster, wind_mph=game["wind_mph"], dome=home_feat["dome"])
        away_side, away_list = build_side(away_feat, away_players, blocked, roster, wind_mph=game["wind_mph"], dome=home_feat["dome"])
        spread = float(game["spread_line"] or 0.0)
        home_side["favored_by"] = spread
        away_side["favored_by"] = -spread
        home_side["altitude_ft"] = game["altitude_ft"] if "altitude_ft" in game.keys() else None
        away_side["travel_miles"] = game["away_travel_miles"]
        _matchup_scale(conn, season, week, game["away_team"], game["home_team"], away_list, home_list)
        _apply_madden(conn, season, week, game["away_team"], game["home_team"], away_side, away_list, home_side, home_list)
        seed = season * 1000 + week * 10 + (sum(ord(ch) for ch in game["game_key"]) % 997)
        result = simulate_game(home_side, away_side, n_sims=n_sims, seed=seed)
        label = f"{game['away_team']}@{game['home_team']}"
        written += _store_market(conn, slate_id, game, label, result, n_sims)
        books = _books(conn, label)
        for side, team, listing, plays in (
            (0, game["away_team"], away_list, {"pass_plays": result["pass_plays"][:, 0], "rush_plays": result["rush_plays"][:, 0], "touchdowns": result["touchdowns"][:, 0]}),
            (1, game["home_team"], home_list, {"pass_plays": result["pass_plays"][:, 1], "rush_plays": result["rush_plays"][:, 1], "touchdowns": result["touchdowns"][:, 1]}),
        ):
            for row in player_lines(plays, listing, n_sims=n_sims, seed=seed + side + 3, books=books):
                if row["active"] != "ok":
                    continue
                _insert_row(conn, slate_id, game, label, row, n_sims)
                written += 1
    conn.commit()
    return {"slate_id": slate_id, "season": season, "week": week, "games": len(games), "rows": written, "n_sims": n_sims}


def current_week(conn, season: int = 2026) -> int | None:
    """ESPN's regular-season calendar first, then roll forward once that week is final.

    ESPN's 2026 calendar windows run Wednesday 2:00 AM CT to Wednesday, so a
    Tuesday-morning publish would still see last week if we trusted the calendar
    alone. After every game in the live week is final (Monday Night included),
    open the next regular-season week so matchups load on Tuesday morning.
    """
    try:
        from hub.nfl_calendar import espn_week
        live = espn_week(season)
    except Exception:
        live = None
    week = live
    if week is None:
        try:
            row = conn.execute(
                """
                SELECT MIN(week) FROM nfl_game_context
                 WHERE season=? AND home_score IS NULL
                """,
                (season,),
            ).fetchone()
        except Exception:
            row = None
        if row and row[0] is not None:
            week = int(row[0])
        else:
            try:
                last = conn.execute(
                    "SELECT MAX(week) FROM nfl_game_context WHERE season=?",
                    (season,),
                ).fetchone()
            except Exception:
                last = None
            week = None if not last or last[0] is None else int(last[0])
    if week is None:
        return None
    try:
        if _week_is_complete(conn, season, week):
            nxt = week + 1
            if nxt <= 18 and _week_has_games(conn, season, nxt):
                return nxt
    except Exception:
        pass
    return week


def _week_is_complete(conn, season: int, week: int) -> bool:
    """True when every game in `week` is final. ESPN first, then the local slate."""
    try:
        from hub.nfl_calendar import espn_week_scoreboard, events_are_final
        payload = espn_week_scoreboard(season, week)
        events = (payload or {}).get("events") or []
        if events:
            return events_are_final(events)
    except Exception:
        pass
    try:
        rows = conn.execute(
            """
            SELECT home_score FROM nfl_game_context
             WHERE season=? AND week=? AND source='nflverse'
            """,
            (season, week),
        ).fetchall()
        if not rows:
            return False
        return all(row[0] is not None for row in rows)
    except Exception:
        return False


def _week_has_games(conn, season: int, week: int) -> bool:
    """True when the next slate is already on the ESPN board or in the schedule."""
    try:
        from hub.nfl_calendar import espn_week_scoreboard
        payload = espn_week_scoreboard(season, week)
        if payload and (payload.get("events") or []):
            return True
    except Exception:
        pass
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) FROM nfl_game_context
             WHERE season=? AND week=? AND source='nflverse'
            """,
            (season, week),
        ).fetchone()
        return bool(row and int(row[0] or 0) > 0)
    except Exception:
        return False


def simulate_matchup(spec: dict, n: int = N_SIMS, seed: int = 1) -> dict:
    """Browser-matching game. The PWA calls the same draws in sim-engine.js."""
    from hub.nfl_engine import simulate_matchup as run
    return run(spec, n, seed)


def _apply_tracking(player: dict) -> None:
    """Route x TPRR targets, plus the shrunk environment, success, and history scales."""
    route = player.get("route_pct")
    rate = player.get("tprr")
    if route and rate:
        player["target_share"] = float(route) * float(rate)
    env = float(player.get("env_mult") or 1.0)
    succ = float(player.get("success_mult") or 1.0)
    hist = float(player.get("vs_opp_mult") or 1.0)
    scale = env * succ * (0.9 + 0.1 * hist)
    player["ypc"] = float(player.get("ypc") or 4.2) * scale
    player["ypt"] = float(player.get("ypt") or 8.0) * scale
    if player.get("open_pct") is not None and player.get("catch_rate") is not None:
        player["catch_rate"] = clamp(float(player["catch_rate"]) * (0.85 + 0.15 * float(player["open_pct"])), 0.4, 0.86)


def _drive_td(off_epa, def_epa) -> float:
    strength = float(off_epa or 0.0) - float(def_epa or 0.0)
    return clamp(TD_BASE + TD_EPA * strength, 0.08, 0.38)


def _drive_fg(side: dict) -> float:
    return FG_RATE


def _pass_rate(side: dict) -> float:
    base = float(side.get("pass_rate") or 0.56) + float(side.get("proe") or 0.0)
    favored = float(side.get("favored_by") or 0.0)
    return clamp(base - clamp(favored / 80.0, -0.06, 0.06), 0.40, 0.72)


def _noisy_shares(rng, shares: list[float], n_sims: int, widths: list[float] | None = None) -> np.ndarray:
    base = np.array([max(value, 0.0) for value in shares], dtype=float)
    if base.sum() <= 0:
        base = np.ones(len(shares))
    base = base / base.sum()
    if widths is None:
        noise = rng.normal(1.0, SHARE_NOISE, size=(n_sims, len(shares)))
    else:
        noise = np.column_stack([rng.normal(1.0, width, n_sims) for width in widths])
    drawn = np.clip(base * noise, 0.001, None)
    return drawn / drawn.sum(axis=1, keepdims=True)


def _allocate_matrix(rng, counts: np.ndarray, shares: np.ndarray) -> np.ndarray:
    """shares is (sims, players). counts is (sims,)."""
    taken = np.zeros((len(counts), shares.shape[1]), dtype=float)
    remaining = counts.astype(int)
    consumed = np.zeros(len(counts))
    for index in range(shares.shape[1]):
        left = np.clip(1.0 - consumed, 1e-6, None)
        probability = np.clip(shares[:, index] / left, 0.0, 1.0)
        draw = rng.binomial(np.maximum(remaining, 0), probability).astype(float)
        taken[:, index] = draw
        remaining = remaining - draw.astype(int)
        consumed = consumed + shares[:, index]
    return taken.T


def _prop(player: dict, stat: str, values: np.ndarray) -> dict:
    mean = float(values.mean())
    return {
        "market": "player",
        "team": player["team"],
        "player_name": player["player_name"],
        "position": player["position"],
        "stat": stat,
        "line": None,
        "side": None,
        "sim_mean": mean,
        "p_over": None,
        "p_event": None,
        "fair_american": None,
        "p10": float(np.quantile(values, 0.10)),
        "p50": float(np.quantile(values, 0.50)),
        "p90": float(np.quantile(values, 0.90)),
        "active": "ok",
        "drivers": player.get("drivers") or "",
    }


def _prior_team(conn, season: int, week: int, team: str) -> dict:
    row = conn.execute(
        """
        SELECT AVG(off_epa) off_epa, AVG(def_epa) def_epa, AVG(pass_rate) pass_rate,
               AVG(proe) proe, AVG(plays_per_drive) plays_per_drive, AVG(pace_plays) pace_plays,
               AVG(rz_td_rate) rz_td_rate, AVG(success_rate) success_rate
          FROM nfl_team_weeks
         WHERE season=? AND week<? AND team=?
        """,
        (season, week, team),
    ).fetchone()
    if row is None or row["off_epa"] is None:
        return {"off_epa": 0.0, "def_epa": 0.0, "pass_rate": 0.56, "proe": 0.0, "plays_per_drive": 6.0}
    return {key: row[key] for key in row.keys()}


def _prior_players(conn, season: int, week: int, team: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT player_name,
               MAX(position) position,
               SUM(targets) targets,
               SUM(carries) carries,
               SUM(receptions) receptions,
               SUM(rec_yards) rec_yards,
               SUM(rush_yards) rush_yards,
               SUM(pass_yards) pass_yards,
               SUM(pass_attempts) pass_attempts,
               SUM(completions) completions,
               SUM(rec_tds) rec_tds,
               SUM(rush_tds) rush_tds,
               SUM(pass_tds) pass_tds,
               SUM(interceptions) interceptions,
               SUM(rz_targets) rz_targets,
               SUM(rz_carries) rz_carries,
               COUNT(*) games
          FROM nfl_player_weeks
         WHERE season=? AND week<? AND team=?
         GROUP BY player_name
        """,
        (season, week, team),
    ).fetchall()
    team_targets = sum(row["targets"] or 0 for row in rows) or 1.0
    team_carries = sum(row["carries"] or 0 for row in rows) or 1.0
    team_rz = sum((row["rz_targets"] or 0) + (row["rz_carries"] or 0) for row in rows) or 1.0
    prepared = [_row_to_player(row, team=team, week=week, team_targets=team_targets, team_carries=team_carries, team_rz=team_rz) for row in rows]
    _blend_recent(conn, season, week, team, prepared)
    return prepared


def _row_to_player(row, *, team: str, week: int, team_targets: float, team_carries: float, team_rz: float) -> dict:
    position = row["position"] or "WR"
    targets = row["targets"] or 0.0
    carries = row["carries"] or 0.0
    rec_tds = row["rec_tds"] or 0.0
    rush_tds = row["rush_tds"] or 0.0
    rz = (row["rz_targets"] or 0.0) + (row["rz_carries"] or 0.0)
    return {
        "player_name": row["player_name"],
        "team": team,
        "position": position,
        "targets_n": targets,
        "carries_n": carries,
        "rz_n": rz,
        "rec_tds_n": rec_tds,
        "rush_tds_n": rush_tds,
        "target_share": targets / team_targets,
        "carry_share": carries / team_carries,
        "td_share": rz / team_rz if rz else (rec_tds + rush_tds) / max(team_rz, 1.0),
        "catch_rate": (row["receptions"] or 0.0) / targets if targets >= 8 else 0.6,
        "ypt": (row["rec_yards"] or 0.0) / targets if targets >= 8 else 8.0,
        "ypc": (row["rush_yards"] or 0.0) / carries if carries >= 8 else 4.2,
        "ypa": (row["pass_yards"] or 0.0) / row["pass_attempts"] if (row["pass_attempts"] or 0) >= 30 else 7.0,
        "comp_rate": (row["completions"] or 0.0) / row["pass_attempts"] if (row["pass_attempts"] or 0) >= 30 else 0.64,
        "rush_td_per_carry": rush_tds / carries if carries >= 8 else 0.02,
        "pass_td_rate": (row["pass_tds"] or 0.0) / row["pass_attempts"] if (row["pass_attempts"] or 0) >= 30 else 0.045,
        "int_rate": (row["interceptions"] or 0.0) / row["pass_attempts"] if (row["pass_attempts"] or 0) >= 30 else 0.022,
        "rec_td_rate": rec_tds / targets if targets >= 8 else 0.04,
        "pass_attempts_n": row["pass_attempts"] or 0.0,
        "games": int(row["games"] or 0),
        "drivers": f"prior weeks < {week}; recent form blended with the season; target share {targets / team_targets:.2f}",
    }


def _blend_recent(conn, season: int, week: int, team: str, prepared: list[dict]) -> None:
    """Last three weeks count 60 percent, the rest of the season 40."""
    rows = conn.execute(
        """
        SELECT player_name, SUM(targets) targets, SUM(carries) carries, SUM(receptions) receptions,
               SUM(rec_yards) rec_yards, SUM(rush_yards) rush_yards, SUM(pass_yards) pass_yards,
               SUM(pass_attempts) pass_attempts, SUM(completions) completions, COUNT(*) games
          FROM nfl_player_weeks
         WHERE season=? AND week<? AND week>=? AND team=?
         GROUP BY player_name
        """,
        (season, week, max(week - 3, 1), team),
    ).fetchall()
    recent = {row["player_name"]: row for row in rows}
    for player in prepared:
        row = recent.get(player["player_name"])
        if row is None:
            continue
        if (row["pass_attempts"] or 0) >= 20:
            player["ypa"] = 0.6 * ((row["pass_yards"] or 0) / row["pass_attempts"]) + 0.4 * player["ypa"]
            player["comp_rate"] = 0.6 * ((row["completions"] or 0) / row["pass_attempts"]) + 0.4 * player["comp_rate"]
        if (row["carries"] or 0) >= 8:
            player["ypc"] = 0.6 * ((row["rush_yards"] or 0) / row["carries"]) + 0.4 * player["ypc"]
        if (row["targets"] or 0) >= 6:
            player["ypt"] = 0.6 * ((row["rec_yards"] or 0) / row["targets"]) + 0.4 * player["ypt"]
    _weight_recent_usage(conn, season, week, team, prepared)


def _weight_recent_usage(conn, season: int, week: int, team: str, players: list[dict]) -> None:
    """70 percent of the last three weeks' share of team carries or targets, 30 percent of the season share."""
    from hub.nfl_roster import recompute_shares
    weeks = [row[0] for row in conn.execute(
        """
        SELECT DISTINCT week FROM nfl_player_weeks
         WHERE season=? AND week<? AND team=?
         ORDER BY week DESC LIMIT 3
        """,
        (season, week, team),
    )]
    if not weeks:
        recompute_shares(players)
        return
    weights = {game_week: 4 / (2 ** index) for index, game_week in enumerate(weeks)}
    rows = conn.execute(
        """
        SELECT player_name, week, carries, targets FROM nfl_player_weeks
         WHERE season=? AND week<? AND team=?
        """,
        (season, week, team),
    ).fetchall()
    by_player: dict[str, dict] = {}
    team_week = {game_week: {"carries": 0.0, "targets": 0.0} for game_week in weeks}
    season_team = {"carries": 0.0, "targets": 0.0}
    for row in rows:
        slot = by_player.setdefault(row["player_name"], {"carries": {}, "targets": {}, "season_carries": 0.0, "season_targets": 0.0})
        for column in ("carries", "targets"):
            value = row[column] or 0
            slot[column][row["week"]] = slot[column].get(row["week"], 0) + value
            slot[f"season_{column}"] += value
            season_team[column] += value
            if row["week"] in team_week:
                team_week[row["week"]][column] += value
    for player in players:
        slot = by_player.get(player["player_name"])
        if slot is None:
            continue
        for column, field in (("carries", "carries_n"), ("targets", "targets_n")):
            recent_player = sum(weights[game_week] * slot[column].get(game_week, 0) for game_week in weeks)
            recent_team = sum(weights[game_week] * team_week[game_week][column] for game_week in weeks)
            if recent_team <= 0 or season_team[column] <= 0:
                continue
            recent_share = recent_player / recent_team
            season_share = slot[f"season_{column}"] / season_team[column]
            player[field] = (0.7 * recent_share + 0.3 * season_share) * season_team[column]
    recompute_shares(players)


def _matchup_scale(conn, season: int, week: int, away: str, home: str, away_list: list, home_list: list) -> None:
    """Scale efficiency by how many yards this defense has allowed versus the league."""
    factors = _allowed_factors(conn, season, week)
    for team, listing, opponent in ((away, away_list, home), (home, home_list, away)):
        factor = factors.get(opponent) or {}
        for player in listing:
            if player["position"] == "QB" and factor.get("pass"):
                player["ypa"] *= factor["pass"]
            elif player["position"] == "RB" and factor.get("rush"):
                player["ypc"] *= factor["rush"]
            elif factor.get("rec"):
                player["ypt"] *= factor["rec"]
            player["drivers"] = (player.get("drivers") or "") + f"; opponent {opponent} defense scale"


def _allowed_factors(conn, season: int, week: int) -> dict:
    rows = conn.execute(
        """
        SELECT team, week, SUM(pass_yards) pass_yards, SUM(rush_yards) rush_yards, SUM(rec_yards) rec_yards
          FROM nfl_player_weeks
         WHERE season=? AND week<?
         GROUP BY team, week
        """,
        (season, week),
    ).fetchall()
    games = conn.execute(
        """
        SELECT week, away_team, home_team FROM nfl_game_context
         WHERE season=? AND week<? AND source='nflverse'
        """,
        (season, week),
    ).fetchall()
    offense = {(row["team"], row["week"]): row for row in rows}
    bucket = {"pass": {}, "rush": {}, "rec": {}}
    for game in games:
        away_off = offense.get((game["away_team"], game["week"]))
        home_off = offense.get((game["home_team"], game["week"]))
        if away_off is not None:
            bucket["pass"].setdefault(game["home_team"], []).append(away_off["pass_yards"] or 0)
            bucket["rush"].setdefault(game["home_team"], []).append(away_off["rush_yards"] or 0)
            bucket["rec"].setdefault(game["home_team"], []).append(away_off["rec_yards"] or 0)
        if home_off is not None:
            bucket["pass"].setdefault(game["away_team"], []).append(home_off["pass_yards"] or 0)
            bucket["rush"].setdefault(game["away_team"], []).append(home_off["rush_yards"] or 0)
            bucket["rec"].setdefault(game["away_team"], []).append(home_off["rec_yards"] or 0)
    league = {kind: (sum(sum(values) for values in groups.values()) / max(sum(len(values) for values in groups.values()), 1)) for kind, groups in bucket.items()}
    factors = {}
    teams = set(bucket["pass"]) | set(bucket["rush"]) | set(bucket["rec"])
    for team in teams:
        factors[team] = {}
        for kind, groups in bucket.items():
            values = groups.get(team) or []
            if not values or not league[kind]:
                continue
            mean = sum(values) / len(values)
            factors[team][kind] = clamp(mean / league[kind], 0.90, 1.10)
    return factors


def _blocked(conn, season: int, week: int) -> set[str]:
    rows = []
    for row in conn.execute(
        """
        SELECT player_name, status, week, report_date, fetched_at
          FROM nfl_availability
         WHERE season=? AND (week IS NULL OR week<=?)
        """,
        (season, week),
    ):
        rows.append(dict(row))
    for row in conn.execute(
        """
        SELECT player_name, game_status, practice, source, fetched_at
          FROM injury_reports WHERE sport='nfl'
        """
    ):
        rows.append({
            "player_name": row["player_name"],
            "status": row["game_status"],
            "practice": row["practice"],
            "fetched_at": row["fetched_at"],
            "week": week,
        })
    blocked = availability_keys(rows)
    # 12/25 guard: a current-week Out/Doubtful/inactive report beats an ESPN roster "active".
    # ESPN "active" only clears it when that report is older than the ESPN update AND practice was full.
    week_blocks: dict[str, dict] = {}
    try:
        for row in conn.execute(
            """
            SELECT player_name, game_status, practice, report_time, fetched_at, week
              FROM injury_reports WHERE sport='nfl'
            """
        ):
            status = (row["game_status"] or "").strip().lower()
            if status not in {"out", "doubtful", "inactive", "injured reserve", "ir"}:
                continue
            if row["week"] is not None and int(row["week"]) != int(week):
                continue
            stamp = str(row["report_time"] or row["fetched_at"] or "")
            for key in (name_key(row["player_name"]), snap_name_key(row["player_name"])):
                prev = week_blocks.get(key)
                if prev is None or stamp >= prev["stamp"]:
                    week_blocks[key] = {"stamp": stamp, "practice": (row["practice"] or "").strip().lower()}
    except Exception:
        week_blocks = {}
    try:
        for row in conn.execute(
            """
            SELECT player_name, status, week, report_date, fetched_at
              FROM nfl_availability
             WHERE season=? AND week=?
            """,
            (season, week),
        ):
            status = (row["status"] or "").strip().lower()
            if status not in {"out", "doubtful", "inactive", "ina", "ir", "injured reserve"}:
                continue
            stamp = str(row["report_date"] or row["fetched_at"] or "")
            for key in (name_key(row["player_name"]), snap_name_key(row["player_name"])):
                prev = week_blocks.get(key)
                if prev is None or stamp >= prev["stamp"]:
                    week_blocks[key] = {"stamp": stamp, "practice": (prev or {}).get("practice", "")}
    except Exception:
        pass
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='nfl_espn_roster'").fetchone():
        for row in conn.execute("SELECT player_name, status, fetched_at FROM nfl_espn_roster"):
            status = (row["status"] or "").lower()
            if status in {"injured reserve", "ir", "practice-squad", "practice squad", "suspended"}:
                blocked.add(name_key(row["player_name"]))
                blocked.add(snap_name_key(row["player_name"]))
                continue
            if status not in {"active", "day-to-day"}:
                continue
            keys = (name_key(row["player_name"]), snap_name_key(row["player_name"]))
            report = week_blocks.get(keys[0]) or week_blocks.get(keys[1])
            if report is not None:
                espn_stamp = str(row["fetched_at"] or "")
                older = bool(report["stamp"]) and bool(espn_stamp) and report["stamp"] < espn_stamp
                full = report["practice"].startswith("full")
                if not (older and full):
                    blocked.add(keys[0])
                    blocked.add(keys[1])
                    continue
            blocked.discard(keys[0])
            blocked.discard(keys[1])
    return blocked


def _rostered_players(conn, season: int, week: int, team: str) -> list[dict]:
    from hub.nfl_roster import apply_moves, changes_for, history_for, keep_current_club
    players = _prior_players(conn, season, week, team)
    changes = changes_for(conn, season, week)
    if changes:
        arrivals = [row for row in changes if row.get("new_team") == team and row.get("old_team") != team]
        players = apply_moves(players, team, changes, history_for(conn, season, week, arrivals))
    return keep_current_club(conn, team, players)


def _roster(conn) -> dict[str, str]:
    found = {}
    for row in conn.execute("SELECT name, team FROM players WHERE sport='nfl' AND team IS NOT NULL"):
        found[name_key(row["name"])] = _canon(row["team"])
        found[snap_name_key(row["name"])] = _canon(row["team"])
    for row in conn.execute(
        """
        SELECT player_name, team FROM nfl_player_weeks
         WHERE season=(SELECT MAX(season) FROM nfl_player_weeks)
        """
    ):
        found.setdefault(name_key(row["player_name"]), row["team"])
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='nfl_espn_roster'").fetchone():
        from collections import defaultdict
        hits = defaultdict(set)
        for row in conn.execute("SELECT player_name, team, status FROM nfl_espn_roster"):
            if (row["status"] or "").lower() not in {"active", "day-to-day"}:
                continue
            club = _canon(row["team"] or "")
            if not club:
                continue
            for key in (name_key(row["player_name"]), snap_name_key(row["player_name"])):
                hits[key].add(club)
        for key, clubs in hits.items():
            if len(clubs) == 1:
                found[key] = next(iter(clubs))
            elif len(clubs) > 1:
                found[key] = set(clubs)
    return found


def _store_market(conn, slate_id: int, game, label: str, result: dict, n_sims: int) -> int:
    margin = result["home_margin"]
    total = result["total"]
    specs = [
        ("spread", game["home_team"], "home_margin", margin, game["spread_line"]),
        ("total", None, "total", total, game["total_line"]),
        ("team_total", game["home_team"], "team_total", result["scores"][:, 1], None),
        ("team_total", game["away_team"], "team_total", result["scores"][:, 0], None),
    ]
    count = 0
    for market, team, stat, values, line in specs:
        if market == "spread" and line is not None:
            p_over = float((values - float(line) > 0).mean())
            side = "home"
            note = "home cover probability; a positive nflverse spread_line means the home team is favored"
        else:
            p_over = None if line is None else float((values > float(line)).mean())
            side = "over" if market in {"total", "team_total"} else "home"
            note = "drive sim"
        _insert_row(conn, slate_id, game, label, {
            "market": market,
            "team": team,
            "player_name": None,
            "position": None,
            "stat": stat,
            "line": line,
            "side": side,
            "sim_mean": float(values.mean()),
            "p_over": p_over,
            "p_event": p_over,
            "fair_american": None if p_over is None else fair_american(p_over),
            "p10": float(np.quantile(values, 0.10)),
            "p50": float(np.quantile(values, 0.50)),
            "p90": float(np.quantile(values, 0.90)),
            "active": "ok",
            "drivers": note,
        }, n_sims)
        count += 1
    return count


def _same_qb(left: str, right: str) -> bool:
    from hub.nfl_roster import normalize_person
    return normalize_person(left) == normalize_person(right)


def _emit(player, stat, values, books, keep, *, capture: bool = False, anytime: bool = False) -> dict:
    row = _finish(player, stat, values, books, anytime=anytime)
    if capture or (keep and keep.get(name_key(player["player_name"])) == stat):
        row["values"] = values
    return row


def _finish(player: dict, stat: str, values: np.ndarray, books: dict | None, *, anytime: bool = False) -> dict:
    row = _prop(player, stat, values)
    if anytime:
        probability = float((values >= 1).mean())
        row["p_event"] = probability
        row["fair_american"] = fair_american(probability)
        row["sim_mean"] = float(values.mean())
    offer = None if not books else books.get((name_key(player["player_name"]), stat))
    if offer is None or offer.get("line") is None:
        return row
    scored = score_line(
        values, float(offer["line"]), stat=stat, games=int(player.get("games") or 0),
        over_price=offer.get("over_price"), under_price=offer.get("under_price"),
    )
    row["line"] = float(offer["line"])
    row["p_over"] = scored["hit_over"]
    row["p_event"] = scored["hit_over"] if not anytime else row["p_event"]
    row["fair_american"] = scored["fair_over"] if not anytime else row["fair_american"]
    row["side"] = scored.get("best_side")
    notes = [row.get("drivers") or "", f"{offer['book']} {offer['line']}"]
    if offer.get("over_price") is not None:
        notes.append(f"over {int(offer['over_price'])}")
    if offer.get("under_price") is not None:
        notes.append(f"under {int(offer['under_price'])}")
    if scored.get("conflict_note"):
        notes.append(scored["conflict_note"])
    if scored.get("best_ev") is not None:
        notes.append(f"EV {scored['best_ev']:+.3f}")
    row["drivers"] = "; ".join(part for part in notes if part)
    return row


def _books(conn, label: str) -> dict:
    """Latest two-way DK/FD line for this game, keyed by name and stat. Unpriced rows stay out."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='prop_lines'").fetchone() is None:
        return {}
    compact = label.replace(" ", "")
    rows = conn.execute(
        """
        SELECT player_name, stat, book, line, over_price, under_price, captured_at
          FROM prop_lines
         WHERE sport='nfl' AND REPLACE(IFNULL(game_label, ''), ' ', '')=?
           AND over_price IS NOT NULL AND under_price IS NOT NULL
         ORDER BY captured_at DESC
        """,
        (compact,),
    ).fetchall()
    found = {}
    for row in rows:
        key = (name_key(row["player_name"] or ""), row["stat"])
        found.setdefault(key, {
            "book": row["book"],
            "line": row["line"],
            "over_price": row["over_price"],
            "under_price": row["under_price"],
        })
    return found


def _apply_madden(conn, season: int, week: int, away: str, home: str, away_side: dict, away_list: list, home_side: dict, home_list: list) -> None:
    """Shift EPA and receiving efficiency only when a stored Madden row exists for this season."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='line_matchups'").fetchone() is None:
        return
    edges = {}
    for row in conn.execute(
        """
        SELECT week, side, blended_pass FROM line_matchups
         WHERE season=? AND week<=? AND away_team=? AND home_team=? AND blended_pass IS NOT NULL
         ORDER BY week DESC
        """,
        (season, week, away, home),
    ):
        edges.setdefault(row["side"], (row["week"], row["blended_pass"]))
    if not edges:
        file_week = _madden_edge(conn, away, home)
        edges = file_week
    for side, team in (("away", away_side), ("home", home_side)):
        if side not in edges:
            continue
        madden_week, edge = edges[side]
        if edge is None:
            continue
        team["off_epa"] = float(team.get("off_epa") or 0.0) + clamp(float(edge) / 250.0, -0.04, 0.04)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='line_player_grades'").fetchone() is None:
        return
    gaps = {}
    for row in conn.execute(
        """
        SELECT team, player_name, matchup_score, week FROM line_player_grades
         WHERE season=? AND week<=? AND team IN (?, ?) AND matchup_score IS NOT NULL
         ORDER BY week DESC
        """,
        (season, week, away, home),
    ):
        gaps.setdefault((row["team"], name_key(row["player_name"])), (row["week"], row["matchup_score"]))
    for player in away_list + home_list:
        found = gaps.get((player["team"], name_key(player["player_name"])))
        if found is None:
            continue
        madden_week, score = found
        factor = 1.0 + clamp(float(score) / 100.0, -0.15, 0.15)
        if player["position"] == "QB":
            player["ypa"] = float(player["ypa"]) * factor
        else:
            player["ypt"] = float(player["ypt"]) * factor
        player["drivers"] = (player.get("drivers") or "") + f"; Madden matchup {float(score):+.1f} from week {int(madden_week)}"


def _madden_edge(conn, away: str, home: str) -> dict:
    """Mean pass-block minus the other team's edge rush when the blended row is empty."""
    found = {}
    for side, offense, defense in (("away", away, home), ("home", home, away)):
        ol = conn.execute(
            """
            SELECT AVG(pass_block), MAX(week) FROM line_player_grades
             WHERE team=? AND group_name='ol' AND pass_block IS NOT NULL
            """,
            (offense,),
        ).fetchone()
        rush = conn.execute(
            """
            SELECT AVG((IFNULL(power_moves,0) + IFNULL(finesse_moves,0)) / 2.0)
              FROM line_player_grades
             WHERE team=? AND group_name='edge' AND (power_moves IS NOT NULL OR finesse_moves IS NOT NULL)
            """,
            (defense,),
        ).fetchone()
        if ol is None or ol[0] is None or rush is None or rush[0] is None:
            continue
        found[side] = (ol[1] or 0, float(ol[0]) - float(rush[0]))
    return found


def _insert_row(conn, slate_id: int, game, label: str, row: dict, n_sims: int) -> None:
    conn.execute(
        """
        INSERT INTO nfl_slate_rows (
          slate_id, season, week, game_key, game_label, kickoff, market, team, player_name,
          position, stat, line, side, sim_mean, p_over, p_event, fair_american, p10, p50, p90,
          n_sims, active_check, drivers
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            slate_id, game["season"], game["week"], game["game_key"], label, game["gameday"],
            row["market"], row.get("team"), row.get("player_name"), row.get("position"), row["stat"],
            row.get("line"), row.get("side"), row.get("sim_mean"), row.get("p_over"), row.get("p_event"),
            row.get("fair_american"), row.get("p10"), row.get("p50"), row.get("p90"), n_sims,
            row.get("active"), row.get("drivers"),
        ),
    )


def _depth(player: dict) -> int:
    value = player.get("depth")
    return 9 if value is None else int(value)


BELLCOW = {"jahmyr gibbs", "saquon barkley", "bijan robinson", "christian mccaffrey"}
MARKET_PULL = 0.58


def carry_cap(player: dict) -> float:
    """68% of the rush share, or 74% for a posted bellcow."""
    from hub.nfl_roster import normalize_person
    if normalize_person(player.get("name") or "") in BELLCOW:
        return 0.74
    rush = player.get("bookRush")
    if rush is not None and float(rush) >= 85:
        return 0.70
    return 0.68



def skill_rush_rate(player: dict) -> float:
    """Jet-sweep / end-around rate from 2026 usage only. Most WRs stay near 0-0.3."""
    if not player or player.get("status") == "out":
        return 0.0
    season = max(0.0, float(player.get("rush_pg") or 0.0))
    logs = player.get("role_log") or []
    recent = None
    if logs:
        recent = sum(float(game.get("carries") or 0.0) for game in logs) / len(logs)
    actual = season if recent is None else 0.5 * season + 0.5 * recent
    if actual < 0.08:
        return 0.0
    return min(actual, 1.5)


def park_skill_carries(players: list[dict]) -> None:
    """WR/TE keep their own 2026 rush rate. They do not take a share of RB carries."""
    backs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
    freed = 0.0
    for player in players:
        if player.get("pos") not in {"WR", "TE"}:
            continue
        if player.get("status") == "out":
            player["_gadget"] = 0.0
            player["_carry"] = 0.0
            continue
        player["_gadget"] = skill_rush_rate(player)
        freed += float(player.get("_carry") or 0.0)
        player["_carry"] = 0.0
    if freed <= 0 or not backs:
        return
    total = sum(float(player.get("_carry") or 0.0) for player in backs)
    if total <= 0:
        share = freed / len(backs)
        for player in backs:
            player["_carry"] = float(player.get("_carry") or 0.0) + share
        return
    for player in backs:
        player["_carry"] = float(player.get("_carry") or 0.0) + freed * float(player.get("_carry") or 0.0) / total


def cap_rush_share(players: list[dict]) -> None:
    """Lead-back cap. The carries above it move to the other active backs, not to receivers."""
    park_skill_carries(players)
    backs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
    if not backs:
        return
    rushers = backs + [player for player in players if player.get("pos") == "QB" and player.get("status") != "out"]
    total = sum(float(player.get("_carry") or 0) for player in rushers)
    if total <= 0:
        return
    lead = max(backs, key=lambda player: float(player.get("_carry") or 0))
    cap = carry_cap(lead)
    if lead["_carry"] / total <= cap:
        return
    removed = float(lead["_carry"]) - cap * total
    lead["_carry"] = cap * total
    others = [player for player in backs if player is not lead]
    if not others:
        lead["_carry"] += removed
        return
    raw = [max(float(player.get("_carry") or 0.0), 0.05) for player in others]
    scale = removed / sum(raw)
    for player, weight in zip(others, raw):
        share = weight * scale
        cap = depth_carry_cap(player)
        room = share if cap is None else max(0.0, cap - float(player.get("_carry") or 0.0))
        player["_carry"] = float(player.get("_carry") or 0.0) + min(share, room)


def restore_depth_chart(players: list[dict]) -> None:
    """Posted DK/FD order leads when two teammates are priced. Depth chart is the fallback."""
    for pos, key, market in (("RB", "_carry", "bookRush"), ("WR", "_weight", "bookRec"), ("TE", "_weight", "bookRec")):
        group = [player for player in players if player.get("pos") == pos and player.get("status") != "out"]
        priced = [player for player in group if player.get(market) is not None]
        if len(priced) >= 2:
            starter = max(priced, key=lambda player: float(player[market]))
        else:
            starter = next((player for player in group if _depth(player) == 0), None)
        if starter is None:
            continue
        for other in group:
            if other is starter:
                continue
            if float(other.get(key) or 0) > float(starter.get(key) or 0):
                starter[key], other[key] = other[key], starter[key]


def _num(value, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _recent_rate(player: dict) -> float:
    if player.get("rush_recent") is not None:
        return max(0.0, float(player["rush_recent"]))
    return max(0.0, float(player.get("rush_pg") or 0.0))


def _near_line(value: float, line) -> float:
    """Keep a blended projection close enough to the posted line that a draw is not a 90% hit."""
    if line in (None, ""):
        return value
    posted = float(line)
    if posted <= 0:
        return value
    return min(max(value, posted * 0.94), posted * 1.06)


def _return_ramp(player: dict) -> float:
    try:
        return max(0.45, min(1.0, float(player.get("return_ramp") or 1.0)))
    except (TypeError, ValueError):
        return 1.0


def assign_rb_carries(players: list[dict], rush_target: float, team_rush_ypg: float | None = None, run_gap: float = 0.0) -> None:
    """Each back's yards are his own carries times yards per carry, blended with his line.

    After that baseline, leftover team rush attempts (rush_target minus QB rushes)
    are given to the remaining backs, mostly the active lead, so a starter being
    out does not shrink the team to 10 carries. The sum of rush yards still cannot
    exceed the team's 2026 average, adjusted a little for the line edge.
    """
    backs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
    backs.sort(key=lambda player: (_depth(player), -_recent_rate(player)))
    plans: list[tuple[dict, float, float]] = []
    for index, player in enumerate(backs):
        recent = _recent_rate(player) * _return_ramp(player)
        ypc = float(player.get("_ypc") or player.get("ypc") or 4.4) or 4.4
        ypc = max(3.4, min(5.3, ypc))
        # Opponent already sits in prepare-side runEff. Do not bake DvP into yards
        # then rebake YPC from yards/carries — that stacked rate runs 10-15% hot.
        season_yards = recent * ypc
        line = player.get("bookRush")
        higher = None
        if line not in (None, ""):
            for other in backs:
                other_line = other.get("bookRush")
                if other is not player and other_line not in (None, "") and float(other_line) >= float(line) * 1.5:
                    higher = float(other_line)
                    break
        if higher is not None:
            season_yards = min(season_yards, float(line) * 1.35)
            recent = min(recent, season_yards / ypc)
        if index < 2 and line not in (None, "") and ypc > 0:
            yards = _near_line(0.45 * season_yards + 0.55 * float(line), line)
            carries = yards / ypc
        else:
            yards = season_yards
            carries = recent
        if index >= 2:
            own = _recent_rate(player)
            carries = min(carries, own)
            yards = min(yards, own * ypc)
        cap = depth_carry_cap(player)
        if cap is not None:
            carries = min(carries, cap)
            yards = min(yards, carries * ypc)
        plans.append((player, max(0.0, carries), max(0.0, yards)))
    priced = [index for index, player in enumerate(backs) if index < 2 and player.get("bookRush") not in (None, "")]
    if len(priced) >= 2:
        left_i, right_i = priced[0], priced[1]
        left = float(backs[left_i]["bookRush"])
        right = float(backs[right_i]["bookRush"])
        if min(left, right) > 0 and max(left, right) / min(left, right) <= 1.20:
            pair = plans[left_i][2] + plans[right_i][2]
            line_share = left / (left + right)
            form_share = (plans[left_i][2] / pair) if pair else line_share
            mixed = 0.5 * form_share + 0.5 * line_share
            for index, share in ((left_i, mixed), (right_i, 1.0 - mixed)):
                player, carries, yards = plans[index]
                new_yards = pair * share
                ratio = (new_yards / yards) if yards else 1.0
                plans[index] = (player, carries * ratio, new_yards)
    if team_rush_ypg:
        cap = float(team_rush_ypg) * max(0.92, min(1.08, 1.0 + float(run_gap) * 0.004))
        total = sum(yards for _player, _carries, yards in plans)
        if total > cap > 0:
            scale = cap / total
            plans = [(player, carries * scale, yards * scale) for player, carries, yards in plans]
    for index, (player, carries, yards) in enumerate(plans):
        if index < 2 and player.get("bookRush") not in (None, ""):
            yards = _near_line(yards, player.get("bookRush"))
            ypc = max(3.4, min(5.3, float(player.get("_ypc") or 4.4)))
            carries = yards / ypc if ypc else carries
            plans[index] = (player, carries, yards)
    for player, carries, yards in plans:
        player["_carry"] = 0.0
        if carries < 0.15:
            player["_gadget"] = 0.0
            continue
        player["_gadget"] = min(carries, 22.0)
        # Keep the shrunk prior YPC. Never rebake from yards that had other multipliers.
        if not player.get("_ypc"):
            player["_ypc"] = max(3.55, min(5.05, yards / carries))
    fill_rush_target(backs, players, rush_target)


def _qb_rush_estimate(players: list[dict]) -> float:
    n = 0.0
    for player in players or []:
        if player.get("pos") != "QB" or player.get("status") == "out":
            continue
        if player.get("_qbStarter") is False:
            continue
        if player.get("_qbStarter") or player.get("qb_rush_pg") is not None:
            n = max(n, _num(player.get("qb_rush_pg")))
    return n


def fill_rush_target(backs: list[dict], players: list[dict], rush_target: float) -> None:
    """Give vacated / missing backfield volume to the remaining active backs."""
    if not backs or not rush_target:
        return
    need = max(0.0, float(rush_target) - _qb_rush_estimate(players))
    total = sum(_num(p.get("_gadget")) for p in backs)
    deficit = need - total
    if deficit <= 0.75:
        return
    from hub.role_cap import vacated_kind
    team = total + _qb_rush_estimate(players)
    if not vacated_kind(players, "carries") and team >= 20 and deficit < 6:
        return

    def cap_for(index: int) -> float:
        if index == 0:
            return 22.0
        if index == 1:
            return 12.0
        return 6.0

    left = deficit
    lead_add = min(left * 0.8, max(0.0, cap_for(0) - _num(backs[0].get("_gadget"))))
    backs[0]["_gadget"] = _num(backs[0].get("_gadget")) + lead_add
    left -= lead_add
    for _pass in range(2):
        if left <= 0.05:
            break
        for i, player in enumerate(backs):
            if left <= 0.05:
                break
            room = max(0.0, cap_for(i) - _num(player.get("_gadget")))
            if room <= 0:
                continue
            take = min(room, left if _pass or i == 0 else left / max(1, len(backs) - i))
            player["_gadget"] = _num(player.get("_gadget")) + take
            left -= take


def _roster_tgt_rate(row: dict) -> float:
    unit = (row or {}).get("unit") or {}
    games = max(0.0, _num(unit.get("g")))
    tgts = max(0.0, _num(unit.get("tgt_n")))
    return tgts / games if games > 0 and tgts > 0 else 0.0



def ensure_usage_keys(player: dict | None) -> None:
    """Every live player must have carry and target-share keys. Missing is 0."""
    if not player:
        return
    if player.get("_carry") is None:
        player["_carry"] = 0.0
    if player.get("_weight") is None:
        player["_weight"] = 0.0
    if player.get("_gadget") is None:
        player["_gadget"] = 0.0


def ensure_live_usage(players: list[dict] | None) -> None:
    for player in players or []:
        ensure_usage_keys(player)


KEPT_EXTRA_MIN_SHARE = 0.03  # floor when a kept WR has no usage history at all (~1 target a game)


def restore_kept_extra_share(live: list[dict]) -> None:
    """A WR kept past the 4-WR cut (kept_extra) gets his own target share from recent games, season rate, or routes.

    Monday 12/14: the rotation cut and the role cap left Roman Wilson at 0.84 targets and Travis Hunter at 0,
    so Hurleman and Meyers kept the targets those two should have taken.
    """
    for player in live or []:
        if not player.get("kept_extra") or player.get("pos") != "WR" or player.get("status") == "out":
            continue
        recent = _num(player.get("role_targets")) if int(player.get("role_n") or 0) >= 2 else 0.0
        season = _num(player.get("tgt_pg_season") if player.get("tgt_pg_season") is not None else player.get("tgt_pg"))
        if recent > 0 and season > 0:
            rate = 0.6 * recent + 0.4 * season
        else:
            rate = recent or season
        if rate <= 0:
            rate = _num(player.get("route_pct")) * _num(player.get("tprr")) * 32.0
        share = max(KEPT_EXTRA_MIN_SHARE, rate / 32.0)
        player["target"] = share
        player["route_pct"] = 0.0
        player["tprr"] = 0.0
        player["_weight"] = max(_num(player.get("_weight")), share * 32.0)
        player["kept_share"] = round(share, 4)


def adopt_roster_catchers(side: dict | None, live: list[dict]) -> None:
    if not side:
        return
    players = side.get("players") or []
    have = {name_key(p.get("name") or "") for p in players}
    for row in side.get("roster") or []:
        if not row or row.get("status") == "out":
            continue
        if row.get("pos") not in {"WR", "TE", "RB"}:
            continue
        key = name_key(row.get("name") or "")
        if not key or key in have:
            continue
        rate = _roster_tgt_rate(row)
        games = _num((row.get("unit") or {}).get("g"))
        tgts = _num((row.get("unit") or {}).get("tgt_n"))
        if games < 4 and tgts < 20:
            continue
        if rate < 1.5:
            continue
        share = min(0.08, rate / 32.0)
        player = {
            "name": row.get("name"),
            "pos": row.get("pos"),
            "status": row.get("status") or "active",
            "depth": 4,
            "target": share,
            "tgt_pg": rate or None,
            "catch": 0.62,
            "_ypr": 10.0,
            "_ypc": 4.3,
            "_open": 1.0,
            "_weight": 0.0,
            "_carry": 0.0,
            "_gadget": 0.0,
            "from_roster": True,
        }
        ensure_usage_keys(player)
        players.append(player)
        live.append(player)
        have.add(key)


def catcher_share(player: dict) -> float:
    share = max(0.0, _num(player.get("target")))
    route = _num(player.get("route_pct")) * _num(player.get("tprr"))
    if route > share:
        share = route
    if share < 0.01 and _num(player.get("tgt_pg")) > 0:
        share = max(share, _num(player.get("tgt_pg")) / 32.0)
    if share < 0.005 and _num(player.get("_weight")) > 0:
        share = max(share, _num(player.get("_weight")) / 32.0)
    from hub.v88 import V88
    pos = player.get("pos")
    if pos == "TE":
        share *= float(V88["te_target"])
    elif pos == "RB":
        share *= float(V88["rb_target"])
    return share


def target_attempt_budget(qb: dict | None, pass_plays: float, throwaway) -> float:
    att = _num(qb.get("_cal_att")) if qb and qb.get("_cal_att") is not None else _num(pass_plays)
    if att <= 0:
        return 0.0
    raw = 0.06 if throwaway is None else float(throwaway)
    if 0 < raw < 0.12:
        keep = max(0.93, min(0.95, 1.0 - raw))
    else:
        keep = 0.94
    return att * keep


def anchor_team_targets(players: list[dict], live: list[dict], side: dict | None, qb: dict | None, pass_plays: float, throwaway) -> None:
    """Set team targets to ~0.93–0.95 of the QB's projected attempts and split by share."""
    adopt_roster_catchers(side, live)
    restore_kept_extra_share(live)
    ensure_live_usage(live)
    skill = [
        p for p in (live or [])
        if p.get("pos") in {"RB", "WR", "TE"} and p.get("status") != "out"
    ]
    if not skill:
        return
    budget = target_attempt_budget(qb, pass_plays, throwaway)
    if budget <= 0:
        return
    weights = [catcher_share(p) for p in skill]
    total = sum(weights)
    if total <= 0:
        weights = [1.0 if p.get("pos") == "WR" else 0.6 if p.get("pos") == "TE" else 0.3 for p in skill]
        total = sum(weights)
    for player, weight in zip(skill, weights):
        next_w = budget * weight / total
        prev = _num(player.get("_weight"))
        ratio = next_w / prev if prev > 0.15 else None
        player["_weight"] = next_w
        catch_rate = max(0.45, min(0.85, _num(player.get("catch"), 0.64) or 0.64))
        if ratio is not None:
            if player.get("_cal_rec") is not None:
                player["_cal_rec"] = max(0.0, _num(player.get("_cal_rec")) * ratio)
            if player.get("_cal_yds") is not None:
                player["_cal_yds"] = max(0.0, _num(player.get("_cal_yds")) * ratio)
        else:
            if player.get("_cal_rec") is None or _num(player.get("_cal_rec")) < 0.05:
                player["_cal_rec"] = next_w * catch_rate
            if player.get("_cal_yds") is None or _num(player.get("_cal_yds")) < 0.5:
                player["_cal_yds"] = _num(player.get("_cal_rec")) * (_num(player.get("_ypr") or player.get("ypr"), 11.0) or 11.0)
        if player.get("_cal_rec") is not None:
            player["_cal_rec"] = min(_num(player.get("_cal_rec")), next_w * catch_rate)
        if player.get("_cal_yds") is not None and _num(player.get("_cal_rec")) > 0:
            ypr = _num(player.get("_cal_yds")) / max(0.2, _num(player.get("_cal_rec")))
            player["_cal_yds"] = _num(player.get("_cal_rec")) * max(4.0, min(18.0, ypr or 11.0))


def clamp_team_carries(players: list[dict], rush_target: float) -> None:
    live = [p for p in (players or []) if p.get("status") != "out"]
    backs = [p for p in live if p.get("pos") == "RB"]
    qb_rush = sum(_num(p.get("_gadget")) for p in live if p.get("pos") == "QB" and p.get("_qbStarter"))
    rb = sum(_num(p.get("_gadget")) for p in backs)
    team = rb + qb_rush
    if team > 32 and rb > 0:
        scale = max(0.05, (31.9 - qb_rush) / rb)
        for player in backs:
            if player.get("_gadget"):
                player["_gadget"] = _num(player.get("_gadget")) * scale
        return
    floor = max(20.0, min(32.0, float(rush_target or 20)))
    if team < 20 and backs:
        fill_rush_target(backs, live, floor)


def fill_target_budget(players: list[dict], pass_plays: float, untargeted_rate, live=None, side=None, qb=None) -> None:
    """Back-compat wrapper. Prefer anchor_team_targets after means are set."""
    anchor_team_targets(players, live or players, side, qb, pass_plays, untargeted_rate)



def blend_market_role(players: list[dict], *, pass_plays: float, rush_target: float, qb: dict | None, sack: float = 0.055, team_rush_ypg: float | None = None, run_gap: float = 0.0) -> None:
    """Backfield yards from each back's own rate blended with his posted line."""
    assign_rb_carries(players, rush_target, team_rush_ypg=team_rush_ypg, run_gap=run_gap)


def _blend_carries(players: list[dict], rush_target: float) -> None:
    backs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
    qb_weight = sum(float(player.get("_carry") or 0) for player in players if player.get("pos") == "QB" and player.get("status") != "out")
    total = sum(float(player.get("_carry") or 0) for player in backs) + qb_weight
    if total <= 0:
        return
    scales = []
    for player in backs:
        market = player.get("bookRush")
        if market is None:
            continue
        expected = (float(player.get("_carry") or 0) / total) * float(rush_target) * float(player.get("_ypc") or 4.4)
        if expected < 1:
            continue
        scales.append((player, _mixed(player, expected, float(market)) / expected))
    for player, scale in scales:
        player["_carry"] = float(player["_carry"]) * scale


def anchor_targets(players: list[dict], pass_plays: float, untargeted_rate: float | None = None) -> float:
    """Give each skill player his own target count. Return the untargeted rate.

    Base targets are the 2026 per-game rate blended with the posted receptions
    line. An injured player's targets are split across the remaining skill
    players in proportion to those bases, then each player is capped. Team
    targets are attempts times one minus the starter's own untargeted rate.
    Targets the caps do not claim stay untargeted instead of landing on one player.
    """
    skill = [player for player in players if player.get("pos") in {"RB", "WR", "TE"}]
    bases = {id(player): _base_targets(player) for player in skill}
    active = [player for player in skill if player.get("status") != "out"]
    vacated = sum(bases[id(player)] for player in skill if player.get("status") == "out")
    active_sum = sum(bases[id(player)] for player in active)
    for player in active:
        base = bases[id(player)]
        extra = vacated * (base / active_sum) if active_sum > 0 else 0.0
        player["_weight"] = _cap_targets(player, base + extra)
        if player.get("pos") == "RB":
            _set_rb_catch_length(player, player["_weight"])
    for player in skill:
        if player.get("status") == "out":
            player["_weight"] = 0.0
    allocated = sum(float(player.get("_weight") or 0.0) for player in active)
    rate = 0.109 if untargeted_rate is None else max(0.0, min(0.4, float(untargeted_rate)))
    if pass_plays <= 0:
        return rate
    budget = float(pass_plays) * (1.0 - rate)
    if allocated > budget > 0:
        scale = budget / allocated
        for player in active:
            player["_weight"] = float(player.get("_weight") or 0.0) * scale
        return rate
    return max(rate, min(0.9, 1.0 - allocated / float(pass_plays)))


def pull_receiving_yards(players: list[dict]) -> None:
    """Aim receiving yards at 45% of the 2026 rate and 55% of the posted line.

    A catch in the drive sim is about 11 yards, so the target count is what
    has to move. Vacated targets cannot push a player past that blend.
    """
    for player in players:
        if player.get("pos") not in {"WR", "TE", "RB"} or player.get("status") == "out":
            continue
        season = player.get("rec_pg")
        line = player.get("bookRec")
        if season is None and line is None:
            continue
        if season is not None and line is not None:
            yards = 0.45 * float(season) + 0.55 * float(line)
        elif line is not None:
            yards = float(line)
        else:
            yards = float(season)
        catches = None
        book_recs = player.get("bookRecs")
        if book_recs not in (None, ""):
            season_rec = None if season is None else float(season) / 11.0
            catches = float(book_recs) if season_rec is None else 0.45 * season_rec + 0.55 * float(book_recs)
            catches = _near_line(catches, book_recs)
        if line is not None:
            yards = _near_line(yards, line)
        ypt = max(8.0, float(player.get("_ypr") or 11.0))
        desired = max(0.0, yards) / ypt
        if catches is not None:
            desired = min(desired, catches / 0.70)
        cap = float(player["tgt_pg"]) * 1.35 if player.get("tgt_pg") not in (None, "") else desired * 1.15
        player["_weight"] = min(max(0.0, desired), max(desired, 0.0) if cap < 0 else max(0.0, min(desired, cap)))


def _base_targets(player: dict) -> float:
    season = player.get("tgt_pg")
    season_f = None if season is None else float(season)
    book = player.get("bookRecs")
    catch = max(float(player.get("catch") or 0.70), 0.45)
    implied = None if book is None else float(book) / catch
    if season_f is not None and implied is not None:
        return max(0.0, 0.45 * season_f + 0.55 * implied)
    if season_f is not None:
        return max(0.0, season_f)
    if implied is not None:
        return max(0.0, implied)
    return 0.0


def _cap_targets(player: dict, value: float) -> float:
    season = player.get("tgt_pg")
    season_f = None if season is None else float(season)
    if player.get("pos") == "RB":
        if season_f is not None and season_f > 4:
            return min(value, season_f * 1.25)
        return min(value, 4.0)
    if season_f is not None:
        return min(value, season_f * 1.40)
    return max(0.0, value)


def _set_rb_catch_length(player: dict, targets: float) -> None:
    """Short running-back catches follow the 2026 yards rate and the yardage line."""
    if targets <= 0.2:
        return
    season = player.get("rec_pg")
    book = player.get("bookRec")
    if season is not None and book is not None:
        yards = 0.45 * float(season) + 0.55 * float(book)
    elif season is not None:
        yards = float(season)
    elif book is not None:
        yards = float(book)
    else:
        return
    catch = max(float(player.get("catch") or 0.70), 0.45)
    receptions = max(targets * catch * 0.85, 0.35)
    player["_ypr"] = max(2.5, min(14.5, yards / receptions))


def _expected_rec(player: dict, share: float, pass_plays: float, qb: dict, sack: float) -> float:
    comp = float(qb.get("_comp") or 0.64)
    ypa = float(qb.get("_ypa_abs") or 7.0)
    opened = float(player.get("_open") or 1.0)
    complete_p = max(0.52, min(0.71, comp * (0.82 + 0.18 * opened)))
    rel = max(0.88, min(1.18, float(player.get("_ypr") or 11.0) / 11.0))
    per_catch = (ypa / max(comp, 0.55)) * rel
    return share * float(pass_plays) * (1.0 - sack) * complete_p * per_catch


def _desired_rec(player: dict, expected: float) -> float | None:
    season = player.get("rec_pg")
    book = player.get("bookRec")
    season_f = None if season is None else float(season)
    book_f = None if book is None else float(book)
    if player.get("pos") == "TE":
        if season_f is not None and book_f is not None:
            return 0.45 * season_f + 0.55 * book_f
        if season_f is not None:
            return season_f
        if book_f is not None:
            return (1.0 - MARKET_PULL) * expected + MARKET_PULL * book_f
        return None
    if season_f is not None and book_f is not None:
        blend = 0.45 * season_f + 0.55 * book_f
        if expected <= blend:
            return None
        return 0.82 * blend
    if season_f is not None and expected > 1.25 * season_f:
        return 0.82 * season_f
    return None


def _mixed(player: dict, expected: float, market: float) -> float:
    return (1.0 - MARKET_PULL) * expected + MARKET_PULL * market


def apply_qb_rush(players: list[dict]) -> None:
    """Starter quarterback rushes at his own rate, blended with a posted rush-yards line.

    Team carry leftovers never move onto the quarterback.
    """
    for player in players:
        if player.get("pos") != "QB":
            continue
        player["_carry"] = 0.0
        if not player.get("_qbStarter") or player.get("qb_rush_pg") is None:
            player["_gadget"] = 0.0
            continue
        carries = max(0.0, float(player.get("qb_rush_pg") or 0.0))
        ypc = float(player.get("qb_rush_ypc") or 4.0)
        recent = [float(game.get("carries") or 0) for game in (player.get("role_log") or []) if float(game.get("carries") or 0) > 0]
        if recent:
            rec = sum(recent) / len(recent)
            if carries > rec + 0.75:
                carries = 0.35 * carries + 0.65 * rec
        carries = max(0.0, min(8.0, carries))
        ypc = max(1.5, min(6.2, ypc))
        line = player.get("bookRush")
        if line not in (None, "") and ypc > 0:
            yards = carries * ypc
            book_car = min(carries + 1.0, float(line) / ypc)
            carries = 0.60 * carries + 0.40 * book_car
            yards = 0.60 * yards + 0.40 * min(float(line), 40.0)
            ypc = yards / carries if carries else ypc
        player["_gadget"] = carries
        player["_ypc"] = ypc
