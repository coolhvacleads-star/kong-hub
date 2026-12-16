"""Write one week's 10,000-draw sim as compact quantiles for the iPad app.

The PWA never resimulates. It reads these 101 percentiles (0 through 100).
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from hub.history import NFL_SOURCE, _parquet
from hub.nfl_center import SCHEDULE_URL
from hub.line_grades import _canon
from hub.nfl_odds import board_lines
from hub.nfl_markets import board_side
from hub.nfl_prop import _context, scale_to_baseline
from hub.nfl_roster import changes_for, enrich_skill, injury_tags, lockdown_names, normalize_person, reconcile_payload, sync as sync_rosters, unavailable_names
from hub.nfl_sunday import apply_game_facts, audit, excluded_names, game_started, prepare, qb1_by_team, questionable_map
from hub.nfl_sim import (
    _apply_madden,
    _blocked,
    _matchup_scale,
    _prior_team,
    _roster,
    _rostered_players,
    build_side,
    current_week,
    player_lines,
    simulate_game,
)
from hub.util import utcnow

PWA_DIR = Path(__file__).resolve().parent.parent / "pwa"
GHOST_NAME = re.compile(r"^[A-Z]\.[A-Za-z][A-Za-z'\-]*$")
ROTATION = {"QB": 2, "RB": 3, "WR": 4, "TE": 2}
# ESPN-active pass catchers the depth chart's 4-WR cut drops (12/14 MNF: Roman Wilson was treated as absent, Travis Hunter was missing).
# Kept as an extra WR, active, when ESPN's injury feed lists him Active.
KEEP_BEYOND_ROTATION = {"roman wilson": "PIT", "travis hunter": "JAX"}
STATS = (
    "pass_yds", "pass_td", "completions", "pass_att", "interceptions",
    "rush_yds", "rush_att", "rush_td",
    "rec_yds", "receptions", "rec_td", "rush_rec_yds", "anytime_td",
)
N_SIMS = 10000
EASTERN = ZoneInfo("America/New_York")
CHICAGO = ZoneInfo("America/Chicago")


def export_week(conn, data_dir, *, season: int = 2026, week: int | None = None, n_sims: int = N_SIMS) -> dict:
    from hub.nfl_engine import VOLUME_FLAGS
    VOLUME_FLAGS.clear()
    week = current_week(conn, season) if week is None else week
    if week is None:
        raise ValueError("no NFL week in the data center")
    synced = sync_rosters(conn, data_dir, season=season, week=week)
    sunday = prepare(data_dir, season=season, week=week)
    by_id = (synced or {}).get("by_id") or {}
    by_norm = (synced or {}).get("by_norm") or {}
    if sunday.get("skill") is not None:
        enrich_skill(sunday["skill"], by_norm)
    # A just-activated player must not stay blocked as IR when the injuries desk has him as Q or active.
    # ESPN Active on the 53 does not override a live Out / IR / Doubtful tag on the same card.
    blocked_now = lockdown_names(conn, data_dir, sunday=sunday, by_id=by_id, by_norm=by_norm, season=season, week=week)
    tags = {**injury_tags(by_id, by_norm), **questionable_map(sunday)}
    coords = _coords(data_dir)
    moves = [
        {"player": row["player_name"], "from": row["old_team"], "to": row["new_team"], "status": row["status"], "note": row["note"]}
        for row in changes_for(conn, season, week)
        if row.get("old_team") != row.get("new_team")
    ]
    games = conn.execute(
        """
        SELECT * FROM nfl_game_context
         WHERE season=? AND week=? AND source='nflverse'
         ORDER BY gameday, game_key
        """,
        (season, week),
    ).fetchall()
    priors = {}
    for club in {game["home_team"] for game in games} | {game["away_team"] for game in games}:
        priors[club] = _rostered_players(conn, season, week, club)
    starters = qb1_by_team(sunday, priors)
    kickoffs = _kickoffs(data_dir, season, week)
    blocked = _blocked(conn, season, week)
    roster = _roster(conn)
    generated = utcnow()
    payload_games = []
    players = []
    bundle = None
    pressure = None
    units = None
    v72 = None
    v73 = None
    v76 = None
    for game in games:
        label = f"{game['away_team']}@{game['home_team']}"
        kick = kickoffs.get((game["away_team"], game["home_team"]), {})
        raw_game = {
            "id": label,
            "away": game["away_team"],
            "home": game["home_team"],
            "date": game["gameday"],
            "kickoff": kick.get("iso"),
            "kickoff_ct": kick.get("label") or game["gameday"],
            "spread": game["spread_line"],
            "total": game["total_line"],
            "roof": game["roof"],
            "wind_mph": game["wind_mph"],
            "altitude_ft": game["altitude_ft"] if "altitude_ft" in game.keys() else None,
        }
        fact = apply_game_facts(raw_game, sunday, _coord_map(coords, data_dir))
        if game["home_score"] is not None:
            fact["completed"] = True
        payload_games.append(fact)
        home = _prior_team(conn, season, week, game["home_team"])
        away = _prior_team(conn, season, week, game["away_team"])
        dome = fact["roof"] in {"indoor", "dome", "canopy", "closed", "retractable"}
        home["dome"] = dome
        away["dome"] = dome
        spread = float(game["spread_line"] or 0.0)
        home["favored_by"] = spread
        away["favored_by"] = -spread
        home["altitude_ft"] = payload_games[-1]["altitude_ft"]
        away["travel_miles"] = game["away_travel_miles"]
        live_wind = None if dome else (fact.get("weather") or {}).get("wind_mph")
        home_players = _rostered_players(conn, season, week, game["home_team"])
        away_players = _rostered_players(conn, season, week, game["away_team"])
        fact["lineup"] = {
            "away": _side_blob(away, away_players, game["away_team"], sunday, blocked_now),
            "home": _side_blob(home, home_players, game["home_team"], sunday, blocked_now),
        }
        if bundle is None:
            from hub.nfl_factors import Bundle
            bundle = Bundle(conn, season, week)
        from hub.nfl_factors import attach
        attach(conn, fact, season, week, bundle)
        if pressure is None:
            pressure = _pressure_inputs(data_dir, season, week)
        if pressure.get("rates"):
            try:
                from hub.pressure_rates import apply as apply_pressure
                apply_pressure(fact["engine"], pressure["rates"], pressure["weights"])
            except Exception as exc:
                print(f"pressure stamp skipped for {fact.get('id')}: {type(exc).__name__}")
        if units is None:
            units = _unit_inputs(data_dir, season, week, conn)
        if units.get("rates"):
            try:
                from hub.nfl_unit_rates import apply as apply_units
                apply_units(fact["engine"], units["rates"])
            except Exception as exc:
                print(f"unit rates stamp skipped for {fact.get('id')}: {type(exc).__name__}")
        if v72 is None:
            v72 = _v72_inputs(data_dir, season, week)
        if v72.get("rates"):
            try:
                from hub.nfl_v72 import apply as apply_v72
                apply_v72(fact["engine"], v72["rates"])
            except Exception as exc:
                print(f"v72 stamp skipped for {fact.get('id')}: {type(exc).__name__}")
        if v73 is None:
            v73 = _v73_inputs(data_dir, season, week)
        if v73.get("rates"):
            try:
                from hub.nfl_v73 import apply as apply_v73
                apply_v73(fact["engine"], v73["rates"])
            except Exception as exc:
                print(f"v73 stamp skipped for {fact.get('id')}: {type(exc).__name__}")
        if v76 is None:
            v76 = _v76_inputs(data_dir, season, week)
        if v76.get("rates"):
            try:
                from hub.nfl_v76 import apply as apply_v76
                apply_v76(fact["engine"], v76["rates"])
            except Exception as exc:
                print(f"v76 stamp skipped for {fact.get('id')}: {type(exc).__name__}")
        seed = season * 1000 + week * 10 + (sum(ord(ch) for ch in game["game_key"]) % 997)
        from hub.nfl_engine import simulate_matchup
        from hub.sources.sportsbooks import offers_for_week, stamp_engine
        flat = []
        for side in (fact["engine"].get("away"), fact["engine"].get("home")):
            if not isinstance(side, dict):
                continue
            for player in side.get("players") or []:
                flat.append({"name": player.get("name"), "team": side.get("team")})
        stamp_engine(fact["engine"], offers_for_week(flat))
        try:
            from hub.locker_room import stamp_engine as stamp_locker
            stamp_locker(fact["engine"])
        except Exception as exc:
            print(f"locker room stamp skipped: {type(exc).__name__}")
        try:
            from hub.model_v48 import stamp_engine as stamp_practice
            stamp_practice(fact["engine"])
        except Exception as exc:
            print(f"practice stamp skipped: {type(exc).__name__}")
        try:
            from hub.referees import stamp_engine as stamp_refs
            stamp_refs(fact["engine"])
        except Exception as exc:
            print(f"referees stamp skipped: {type(exc).__name__}")
        sim = simulate_matchup(fact["engine"], n_sims, seed)
        try:
            from hub.nfl_v73 import attach_sim_spread
            attach_sim_spread(fact, sim)
        except Exception:
            pass
        dvp_by_name = {}
        for side in (fact["engine"].get("away"), fact["engine"].get("home")):
            for player in (side or {}).get("players") or [] if isinstance(side, dict) else []:
                if player.get("dvp"):
                    dvp_by_name[player.get("name")] = player["dvp"]
        for side_key, team in (("away", game["away_team"]), ("home", game["home_team"])):
            starter = starters.get(team)
            grouped: dict[str, dict] = {}
            for prow in sim[side_key]["players"]:
                if prow.get("status") == "out":
                    continue
                specs = _box_stats(prow, starter)
                if not specs:
                    continue
                if GHOST_NAME.match(prow["name"] or ""):
                    continue
                bucket = grouped.setdefault(prow["name"], {
                    "name": prow["name"],
                    "team": team,
                    "opp": game["home_team"] if team == game["away_team"] else game["away_team"],
                    "pos": prow.get("pos"),
                    "depth": prow.get("depth"),
                    "game": label,
                    "proj_targets": round(float(prow.get("targets") or 0), 2),
                    "proj_carries": round(float(prow.get("carries") or 0), 2),
                    "stats": {},
                    "splits": prow.get("splits"),
                    "dvp": dvp_by_name.get(prow["name"]),
                    "usage_flag": prow.get("usage_flag"),
                    "usage_reason": prow.get("usage_reason"),
                    "usage_cap": prow.get("usage_cap"),
                    "role_carries": prow.get("role_carries"),
                    "role_targets": prow.get("role_targets"),
                    "role_n": prow.get("role_n"),
                })
                # v72 fields live on the engine player (sim pack drops them).
                engine_row = None
                side_blob = (fact.get("engine") or {}).get(side_key) or {}
                for item in side_blob.get("players") or []:
                    if item.get("name") == prow.get("name"):
                        engine_row = item
                        break
                if engine_row:
                    for field in (
                        "time_to_throw", "time_to_throw_n", "time_to_throw_source",
                        "rz_tgt_share", "rz_car_share", "gl_tgt_share", "gl_car_share",
                        "rz_tgt", "rz_car", "gl_tgt", "gl_car",
                        "trend", "tgt_share_szn", "tgt_share_l3", "car_share_szn", "car_share_l3",
                        "snap_pct_szn", "snap_pct_l3", "route_pct_szn", "route_pct_l3",
                        "ngs_aggr", "ngs_cpoe", "ngs_air_yards",
                        "ngs_sep", "ngs_cushion", "ngs_yac_oe", "ngs_catch_pct",
                        "ngs_ryoe", "ngs_rush_eff", "ngs_box8",
                        "time_to_throw_l3", "ngs_aggr_l3", "ngs_cpoe_l3", "ngs_air_yards_l3",
                        "ngs_sep_l3", "ngs_cushion_l3", "ngs_yac_oe_l3", "ngs_catch_pct_l3",
                        "ngs_ryoe_l3", "ngs_rush_eff_l3", "ngs_box8_l3",
                    ):
                        if engine_row.get(field) is not None:
                            bucket[field] = engine_row[field]

                for stat, mean, quantiles in specs:
                    offer = _offer(conn, prow["name"], stat)
                    line = None if offer is None else offer["line"]
                    over = None if offer is None else offer["over_price"]
                    under = None if offer is None else offer["under_price"]
                    side = board_side(stat, line, over, under, quantiles)
                    if player_is_backup_qb({"player_name": prow["name"], "position": prow.get("pos")}, starter) and stat in {"pass_yds", "pass_td", "completions", "pass_att", "interceptions"}:
                        side = None
                    bucket["stats"][stat] = {
                        "mean": round(mean, 2),
                        "q": quantiles,
                        "line": line,
                        "book": None if offer is None else offer["book"],
                        "over": over,
                        "under": under,
                        "fetched_at": None if offer is None else offer["captured_at"],
                        "board": side is not None,
                        "board_side": side,
                        "line_source": "live" if side is not None and line is not None else None,
                    }
                    booked = offers_for_week([{"name": prow["name"], "team": team}]).get((normalize_person(prow["name"]), team, stat))
                    if booked:
                        from hub.sources.sportsbooks import apply_shop
                        apply_shop(bucket["stats"][stat], booked, stat)
                _model_lines(bucket)
                if fact.get("completed") or game_started(fact):
                    for block in bucket["stats"].values():
                        block["board"] = False
                        block["board_side"] = None
            for bucket in grouped.values():
                if not bucket["stats"]:
                    continue
                ctx = _context(conn, game, team, next(iter(bucket["stats"])), season, week)
                tag = tags.get(normalize_person(bucket["name"])) or {}
                bucket["injury_status"] = tag.get("injury_status")
                bucket["injury_note"] = tag.get("injury_note")
                bucket["qb1"] = bool(starters.get(team) and normalize_person(starters[team]) == normalize_person(bucket["name"]))
                bucket["defense"] = ctx.get("defense_rank")
                bucket["out"] = ctx.get("teammates_out") or []
                _usage(conn, season, week, bucket)
                move = next((item for item in moves if item["player"] == bucket["name"]), None)
                if move:
                    bucket["move"] = f"{move['from'] or 'none'} to {move['to'] or 'off roster'}"
                players.append(bucket)
    payload = {
        "season": season,
        "week": week,
        "generated_at": generated,
        "n_sims": n_sims,
        "timezone": "America/Chicago",
        "note": "Matchup draws use the same engine as the iPad sim: routes x TPRR, NGS/FTN open rate, opponent history, indoor-outdoor splits, and success rate. Prices stay null when ESPN did not send them.",
        "roster_moves": moves,
        "qb1": list(starters.values()),
        "games": payload_games,
        "players": _dedupe(players),
    }
    _stamp_espn_ids(payload, data_dir, by_norm)
    espn_fixed = reconcile_payload(payload, by_id, by_norm) if by_id or by_norm else []
    from hub.nfl_units import audit_units
    roster_audit = audit_units(conn, bundle.unit_chart) if bundle is not None and getattr(bundle, "unit_chart", None) else {"remaining_count": 0, "remaining": []}
    payload["roster_audit"] = {
        "found": roster_audit.get("found"),
        "fixed": roster_audit.get("fixed"),
        "found_by_position": roster_audit.get("found_by_position"),
        "fixed_by_position": roster_audit.get("fixed_by_position"),
        "remaining_count": roster_audit.get("remaining_count"),
        "espn_fixed": espn_fixed,
        "espn_fixed_count": len(espn_fixed),
    }
    from hub.nfl_engine import VOLUME_FLAGS, audit_pass_volume
    payload["roster_audit"]["volume_clamps"] = list(VOLUME_FLAGS)
    payload["roster_audit"]["volume_audit"] = audit_pass_volume(payload)
    try:
        from hub.locker_room import stamp_payload
        stamp_payload(payload)
    except Exception as exc:
        print(f"locker room payload stamp skipped: {type(exc).__name__}")
    try:
        from hub.model_v48 import stamp_payload as stamp_practice_payload
        stamp_practice_payload(payload)
    except Exception as exc:
        print(f"practice payload stamp skipped: {type(exc).__name__}")
    try:
        from hub.referees import stamp_payload as stamp_refs_payload
        stamp_refs_payload(payload)
    except Exception as exc:
        print(f"referees payload stamp skipped: {type(exc).__name__}")
    try:
        from hub.nfl_v72 import stamp_lines
        latest_dir = PWA_DIR / "data"
        line_note = stamp_lines(payload, latest_dir)
        print("line history:", line_note)
        if v72 and v72.get("rates"):
            payload["v72"] = {
                "sources": v72["rates"].get("sources"),
                "missing": v72["rates"].get("missing"),
                "ol_press_allow_individual": False,
                "ol_press_allow_note": v72["rates"].get("ol_press_allow_note"),
                "league": v72["rates"].get("league"),
            }
        if v73 and v73.get("rates"):
            from hub.nfl_v73 import stamp_games
            line_note = stamp_games(payload, v73["rates"])
            print("nfllines house/OL:", line_note)
            payload["v73"] = {
                "sources": v73["rates"].get("sources"),
                "missing": v73["rates"].get("missing"),
                "counts": v73["rates"].get("counts"),
                "house_note": v73["rates"].get("house_note"),
                "league": v73["rates"].get("league"),
            }
        if v76 and v76.get("rates"):
            from hub.nfl_v76 import stamp_payload as stamp_v76
            stamp_v76(payload, v76["rates"])
    except Exception as exc:
        print(f"line history / v72 payload skipped: {type(exc).__name__}: {str(exc)[:200]}")
    try:
        problems = audit(payload)
    except Exception as exc:
        problems = [f"audit crashed: {type(exc).__name__}: {exc}"]
        print(f"sunday audit crashed, publish continues: {type(exc).__name__}: {exc}", flush=True)
    if roster_audit.get("remaining_count"):
        sample = ", ".join(f"{row['player']} {row['position']} espn {row['espn']} hub {row['hub']}" for row in roster_audit["remaining"][:8])
        problems.append(f"roster mismatches remaining {roster_audit['remaining_count']}: {sample}")
    payload.setdefault("roster_audit", {})["audit_warnings"] = list(problems)
    if problems:
        print("sunday audit warnings (publish continues): " + "; ".join(problems[:12]), flush=True)
    folder = PWA_DIR / "data"
    folder.mkdir(parents=True, exist_ok=True)
    _archive_previous(folder, season, week)
    name = f"week-{season}-{int(week):02d}.json"
    (folder / name).write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    if bundle is not None and getattr(bundle, "dvp", None):
        try:
            from hub.dvp import write as write_dvp
            write_dvp({**bundle.dvp, "generated_at": generated}, folder)
        except Exception as exc:
            print(f"dvp.json skipped: {type(exc).__name__}: {exc}")
    from hub.nfl_roster import roster_mismatches
    team_changes = roster_mismatches(conn, season, week)
    (folder / "roster-moves.json").write_text(json.dumps({
        "season": season,
        "week": week,
        "generated_at": generated,
        "team_changes": team_changes,
        "espn_diff": moves,
    }, indent=2), encoding="utf-8")
    try:
        from hub.streaks import publish_streaks
        streak_note = publish_streaks(conn, folder, week=week, season=season, data_dir=data_dir, sunday=sunday, by_id=by_id, by_norm=by_norm, blocked=blocked_now)
    except Exception as exc:
        streak_note = {"error": type(exc).__name__ + ": " + str(exc)}
    latest = {
        "file": name,
        "generated_at": generated,
        "season": season,
        "week": week,
        "players": len(players),
        "games": len(payload_games),
        "roster_moves": len(team_changes),
        "streaks": streak_note.get("rows") if isinstance(streak_note, dict) else None,
    }
    (folder / "latest.json").write_text(json.dumps(latest, indent=2), encoding="utf-8")
    try:
        from hub.team_stats import publish_team_stats
        latest["team_stats"] = publish_team_stats(data_dir, folder, season=season)
        print("team stats:", latest["team_stats"])
    except Exception as exc:
        print(f"team-stats.json skipped: {type(exc).__name__}: {exc}")
    try:
        from hub.model_v48 import stamp_qb1
        print("model v48 qb1 stamp:", stamp_qb1(PWA_DIR.parent, payload))
    except Exception as exc:
        print(f"model v48 qb1 stamp skipped: {type(exc).__name__}: {exc}")
    return latest


def _archive_previous(folder: Path, season: int, week: int) -> None:
    """Keep the prior week file and make sure the results log still points at it."""
    latest_path = folder / "latest.json"
    if not latest_path.exists():
        return
    try:
        prev = json.loads(latest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    prev_week = prev.get("week")
    if prev_week is None or int(prev_week) == int(week):
        return
    log_path = folder / "results-log.json"
    if log_path.exists():
        try:
            log = json.loads(log_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            log = {"weeks": []}
    else:
        log = {"weeks": []}
    weeks = list(log.get("weeks") or [])
    prev_season = int(prev.get("season") or season)
    if any(int(item.get("week") or 0) == int(prev_week) and int(item.get("season") or 0) == prev_season for item in weeks):
        return
    weeks.append({
        "season": prev_season,
        "week": int(prev_week),
        "snapshot": prev.get("generated_at"),
        "summary": {"note": "Archived when the slate rolled forward. Box scores were not graded in this pass."},
        "rows": [],
        "file": prev.get("file"),
    })
    log["weeks"] = weeks
    log_path.write_text(json.dumps(log), encoding="utf-8")


def _stamp_espn_ids(payload: dict, data_dir, by_norm: dict | None = None) -> None:
    """Attach cached ESPN athlete ids so the iPad can load headshots. No sim inputs change."""
    if not by_norm:
        from hub.nfl_roster import _pull
        _, by_norm, _ = _pull(data_dir)

    def eid(name: str, team: str) -> str:
        rows = by_norm.get(normalize_person(name or "")) or []
        same = [row for row in rows if row.get("team") == team]
        pick = same[0] if len(same) == 1 else (rows[0] if len(rows) == 1 else None)
        return str((pick or {}).get("espn_id") or "")

    for player in payload.get("players") or []:
        player["espn_id"] = eid(player.get("name"), player.get("team"))
    for game in payload.get("games") or []:
        engine = game.get("engine") or {}
        for side in (engine.get("away"), engine.get("home")):
            if not isinstance(side, dict):
                continue
            team = side.get("team")
            for group in ("players", "ol", "dl", "cb", "lb"):
                for player in side.get(group) or []:
                    if isinstance(player, dict) and player.get("name"):
                        player["espn_id"] = eid(player.get("name"), team)


def probs_from_quantiles(quantiles: list[float], line: float) -> dict:
    """Match the PWA. q[k] is the kth percentile."""
    under_at = -1
    le_at = -1
    for index, value in enumerate(quantiles):
        if value < line:
            under_at = index
        if value <= line:
            le_at = index
    p_under = 0.0 if under_at < 0 else under_at / 100.0
    p_le = 0.0 if le_at < 0 else le_at / 100.0
    p_push = max(0.0, p_le - p_under)
    p_over = max(0.0, 1.0 - p_le)
    return {"p_over": p_over, "p_under": p_under, "p_push": p_push}


def _quantiles(values: np.ndarray) -> list[float]:
    levels = np.linspace(0, 1, 101)
    raw = np.quantile(values, levels)
    return [round(float(item), 2) for item in raw]


def _side_blob(features: dict, players: list[dict], team: str, sunday: dict, blocked: set[str]) -> dict:
    skill = ((sunday.get("skill") or {}).get(team) or {})
    tags = questionable_map(sunday)
    notes = {normalize_person(row["name"]): row.get("note") or "" for row in sunday.get("injuries") or []}
    rows = []
    seen = set()
    espn_cleared = {normalize_person(row["name"]) for row in sunday.get("injuries") or [] if str(row.get("status") or "").strip().lower() == "active"}

    def add(name: str, pos: str, depth: int) -> None:
        if GHOST_NAME.match(name or ""):
            return
        key = normalize_person(name)
        if key == "kenny gainwell":
            name = "Kenneth Gainwell"
            key = normalize_person(name)
        if not key or key in seen:
            return
        seen.add(key)
        matches = [player for player in players if normalize_person(player["player_name"]) == key]
        prior = max(matches, key=lambda player: (player.get("carries_n") or 0) + (player.get("targets_n") or 0) + (player.get("pass_attempts_n") or 0)) if matches else None
        if key in blocked and not (KEEP_BEYOND_ROTATION.get(key) == team and key in espn_cleared):
            status = "out"
        elif key in tags:
            status = "Q"
        else:
            status = "active"
        rows.append({
            "name": name,
            "pos": pos if key in KEEP_BEYOND_ROTATION else ((prior or {}).get("position") or pos),
            "depth": depth,
            "status": status,
            "note": notes.get(key) or (tags.get(key) or {}).get("injury_note") or "",
            "target": round(float((prior or {}).get("target_share") or 0), 3),
            "carry": round(float((prior or {}).get("carry_share") or 0), 3),
            "ypa": round(float((prior or {}).get("ypa") or 7.0), 2),
            "ypc": round(float((prior or {}).get("ypc") or 4.2), 2),
            "ypt": round(float((prior or {}).get("ypt") or 8.0), 2),
            "catch": round(float((prior or {}).get("catch_rate") or 0.62), 2),
            "comp": round(float((prior or {}).get("comp_rate") or 0.64), 2),
            "ptd": round(float((prior or {}).get("pass_td_rate") or 0.045), 3),
            "intr": round(float((prior or {}).get("int_rate") or 0.022), 3),
            "rtd": round(float((prior or {}).get("rush_td_per_carry") or 0.03), 3),
            "rectd": round(float((prior or {}).get("rec_td_rate") or 0.04), 3),
            "dropbacks": round(float((prior or {}).get("pass_attempts_n") or 0), 1),
        })

    for pos in ("QB", "RB", "WR", "TE"):
        for index, name in enumerate(((sunday.get("skill") or {}).get(team) or {}).get(pos) or []):
            add(name, pos, index)
        for player in players:
            if player.get("position") == pos and not GHOST_NAME.match(player["player_name"] or ""):
                add(player["player_name"], pos, 8)
    kept = []
    for pos, limit in ROTATION.items():
        group = sorted([row for row in rows if row["pos"] == pos], key=lambda row: row["depth"])
        out_status = {"out", "ir", "doubtful"}
        active = [row for row in group if row["status"] not in out_status]
        inactive = [row for row in group if row["status"] in out_status]
        if pos == "QB":
            kept.extend(active[:1])
            continue
        chosen = active[:limit]
        for index, row in enumerate(chosen):
            row["depth"] = index
        for row in active[limit:]:
            if KEEP_BEYOND_ROTATION.get(normalize_person(row["name"])) == team and pos == "WR":
                row["depth"] = len(chosen)
                row["kept_extra"] = True
                chosen = chosen + [row]
        # Keep one out player as the volume source so backups can absorb his share.
        if inactive:
            chosen = chosen + inactive[:1]
        kept.extend(chosen)
    rows = kept
    return {
        "team": team,
        "offEpa": round(float(features.get("off_epa") or 0), 3),
        "defEpa": round(float(features.get("def_epa") or 0), 3),
        "passRate": round(float(features.get("pass_rate") or 0.56), 3),
        "proe": round(float(features.get("proe") or 0), 3),
        "plays": round(float(features.get("plays_per_drive") or 6), 2),
        "pace": None if features.get("pace_plays") is None else round(float(features["pace_plays"]), 1),
        "olChart": ((sunday.get("skill") or {}).get(team) or {}).get("OL") or [],
        "players": rows,
    }


def _half_line(median: float, floor: float) -> float | None:
    line = math.floor(float(median)) + 0.5
    if line + 1e-9 < floor:
        return None
    return line


def _model_lines(bucket: dict) -> None:
    """Hang a .5 projection line when the book has not posted one."""
    pos = bucket.get("pos")
    depth = bucket.get("depth") if bucket.get("depth") is not None else 9
    targets = float(bucket.get("proj_targets") or 0)
    carries = float(bucket.get("proj_carries") or 0)
    stats = bucket.get("stats") or {}
    anytime = stats.get("anytime_td")
    if anytime is not None:
        chance = float(anytime["mean"] or 0)
        if chance >= 0.22:
            anytime["line"] = 0.5
            anytime["board"] = True
            anytime["board_side"] = "yes"
            anytime["line_source"] = anytime.get("line_source") or "model"
        else:
            anytime["board"] = False
            anytime["board_side"] = None
    specs = (
        ("pass_yds", 169.5, pos == "QB" and depth == 0),
        ("pass_td", 1.5, pos == "QB" and depth == 0),
        ("completions", 16.5, pos == "QB" and depth == 0),
        ("rush_yds", 18.5, pos == "RB" and depth <= 1 and carries >= 8),
        ("rec_yds", 19.5, ((pos == "WR" and depth <= 2) or (pos == "TE" and depth == 0)) and targets >= 3.5),
        ("receptions", 2.5, ((pos == "WR" and depth <= 2) or (pos == "TE" and depth == 0)) and targets >= 3.5),
    )
    for stat, floor, allowed in specs:
        block = stats.get(stat)
        if block is None or not allowed:
            continue
        if block.get("line_source") == "live" and block.get("line") is not None:
            continue
        median = (block.get("q") or [None] * 51)[50]
        if median is None:
            median = block.get("mean")
        if stat == "pass_td":
            line = 1.5
        else:
            line = _half_line(median, floor)
        if line is None:
            block["board"] = False
            block["board_side"] = None
            continue
        block["line"] = line
        block["board"] = True
        block["board_side"] = "over"
        block["line_source"] = "model"


def _box_stats(prow: dict, starter: str | None) -> list[tuple]:
    """Map one simulated player onto the quantile stats the board understands."""
    rows = []
    starter_ok = starter is None or normalize_person(prow["name"]) == normalize_person(starter)
    if prow.get("pos") == "QB" and starter_ok and (prow.get("att") or 0) >= 1:
        rows.append(("pass_yds", prow["passYds"], prow["q"]["pass_yds"]))
        rows.append(("pass_td", prow["passTd"], prow["q"]["pass_td"]))
        rows.append(("completions", prow["comp"], prow["q"]["completions"]))
        rows.append(("pass_att", prow["att"], prow["q"]["pass_att"]))
        rows.append(("interceptions", prow["int"], prow["q"]["interceptions"]))
    if (prow.get("carries") or 0) >= 0.5:
        rows.append(("rush_yds", prow["rushYds"], prow["q"]["rush_yds"]))
        rows.append(("rush_att", prow["carries"], prow["q"]["rush_att"]))
        rows.append(("rush_td", prow["rushTd"], prow["q"]["rush_td"]))
    if prow.get("pos") != "QB" and (prow.get("targets") or 0) >= 0.5:
        rows.append(("receptions", prow["rec"], prow["q"]["receptions"]))
        rows.append(("rec_yds", prow["recYds"], prow["q"]["rec_yds"]))
        rows.append(("rec_td", prow["recTd"], prow["q"]["rec_td"]))
        rows.append(("rush_rec_yds", (prow.get("rushYds") or 0) + (prow.get("recYds") or 0), prow["q"]["rush_rec_yds"]))
    if (prow.get("carries") or 0) >= 0.5 or (prow.get("targets") or 0) >= 0.5:
        rows.append(("anytime_td", prow["anytime"], prow["q"]["anytime_td"]))
    return rows


def _count_curve(template: list, mean: float) -> list:
    """Keep a 101-point curve when the engine stored yards but the stat is a count."""
    if not template:
        return [round(mean, 2)] * 101
    scale = 0 if not template[-1] else mean / template[-1]
    return [round(point * scale, 2) for point in template]


def player_is_backup_qb(row: dict, starter: str | None) -> bool:
    if row.get("position") != "QB" or not starter:
        return False
    return normalize_person(row["player_name"]) != normalize_person(starter)


def _dedupe(players: list[dict]) -> list[dict]:
    kept = {}
    for player in players:
        key = (normalize_person(player["name"]), player.get("team"))
        current = kept.get(key)
        if current is None or len(player.get("stats") or {}) > len(current.get("stats") or {}):
            kept[key] = player
    return list(kept.values())


def _usage(conn, season: int, week: int, bucket: dict) -> None:
    # Keep the engine's carry/target cap flag when it already fired.
    if bucket.get("usage_cap") or bucket.get("usage_flag") == "high":
        return
    column = {"RB": "rush_yards", "QB": "pass_yards", "WR": "rec_yards", "TE": "rec_yards"}.get(bucket.get("pos") or "")
    stat = {"rush_yards": "rush_yds", "pass_yards": "pass_yds", "rec_yards": "rec_yds"}.get(column or "")
    block = (bucket.get("stats") or {}).get(stat or "")
    if column is None or block is None:
        return
    rows = conn.execute(
        f"""
        SELECT {column} volume FROM nfl_player_weeks
         WHERE season=? AND week<? AND player_name=? AND {column} IS NOT NULL AND {column} > 0
         ORDER BY week DESC LIMIT 3
        """,
        (season, week, bucket["name"]),
    ).fetchall()
    if len(rows) < 2:
        return
    recent = sum(row["volume"] for row in rows) / len(rows)
    if recent <= 0:
        return
    q = block.get("q") or []
    ratio = (q[50] if len(q) > 50 else block["mean"]) / recent
    if ratio < 0.60:
        bucket["usage_flag"] = "low"
        bucket["usage_reason"] = "below 60% of the last 3 active games"
    elif ratio > 1.60:
        bucket["usage_flag"] = "high"
        bucket["usage_reason"] = "above 160% of the last 3 active games"


# Home stadiums. nfl_stadiums.json also lists international venues under the same team
# (London, Munich, Rio...), and a team-keyed map kept the last row alphabetically, so
# WSH was forecast at Tottenham Hotspur Stadium in London (11/23 MNF: 36F/5 mph vs real 56F/11-13 mph).
HOME_COORDS = {
    "WSH": (38.9077, -76.8645), "TEN": (36.1665, -86.7713), "BUF": (42.7738, -78.7870),
    "JAX": (30.3239, -81.6373), "DAL": (32.7473, -97.0945), "NYG": (40.8135, -74.0745),
    "NYJ": (40.8135, -74.0745), "LAC": (33.9535, -118.3392), "LAR": (33.9535, -118.3392),
    "DET": (42.3400, -83.0456), "ATL": (33.7554, -84.4008), "CAR": (35.2258, -80.8528),
    "NE": (42.0909, -71.2643), "NO": (29.9511, -90.0812), "PHI": (39.9008, -75.1675),
    "SF": (37.4030, -121.9700), "HOU": (29.6847, -95.4107), "CLE": (41.5061, -81.6995), "MIN": (44.9737, -93.2577),
}


def _in_us(lat, lon) -> bool:
    return 24.0 <= float(lat) <= 50.0 and -125.0 <= float(lon) <= -66.0


def _coords(data_dir) -> dict:
    path = Path(__file__).resolve().parent / "nfl_stadiums.json"
    payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    found = {}
    for row in payload.get("stadiums") or []:
        if row.get("latitude") is None or row.get("team") in found:
            continue
        if not _in_us(row["latitude"], row["longitude"]) or row.get("osm_type") not in (None, "stadium"):
            continue
        found[row.get("team")] = {"latitude": row["latitude"], "longitude": row["longitude"], "data_dir": data_dir}
    for team, (lat, lon) in HOME_COORDS.items():
        found[team] = {"latitude": lat, "longitude": lon, "data_dir": data_dir}
    return found


def _coord_map(coords: dict, data_dir) -> dict:
    for row in coords.values():
        row["data_dir"] = data_dir
    return coords


def _offer(conn, player: str, stat: str) -> dict | None:
    rows = board_lines(conn, player, stat)
    if not rows:
        return None
    priced = [row for row in rows if row.get("over_price") is not None and row.get("under_price") is not None]
    return (priced or rows)[0]


def _kickoffs(data_dir, season: int, week: int) -> dict:
    found = {}
    try:
        frame = _parquet(data_dir, SCHEDULE_URL, NFL_SOURCE)
    except Exception:
        return found
    if "gametime" not in frame.columns:
        return found
    view = frame[(frame["season"] == season) & (frame["week"] == week)]
    for record in view.itertuples(index=False):
        away = _canon(str(getattr(record, "away_team")))
        home = _canon(str(getattr(record, "home_team")))
        day = str(getattr(record, "gameday"))[:10]
        clock = getattr(record, "gametime", None)
        if clock is None or str(clock) in {"None", "nan", ""}:
            continue
        text = str(clock)[:5]
        try:
            local = datetime.fromisoformat(f"{day}T{text}:00").replace(tzinfo=EASTERN)
        except ValueError:
            continue
        central = local.astimezone(CHICAGO)
        hour = central.hour % 12 or 12
        found[(away, home)] = {
            "iso": central.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "label": f"{central.strftime('%a')} {hour}:{central.minute:02d} {'AM' if central.hour < 12 else 'PM'} CT",
        }
    return found


def publish(conn, data_dir, *, season: int = 2026, week: int | None = None) -> dict:
    """Odds, the week sim's inputs, then the quantile file. One command."""
    from hub.line_grades import refresh as refresh_line_grades
    from hub.nfl_odds import refresh as refresh_odds
    from hub.nfl_stadiums import load as load_stadiums

    odds = refresh_odds(conn, data_dir, season=season, week=week)
    stadiums = load_stadiums(conn)
    try:
        madden = refresh_line_grades(conn, data_dir)
        madden_note = {"iteration": madden.get("iteration"), "players": madden.get("players")}
    except (RuntimeError, OSError) as exc:
        madden_note = {"unavailable": str(exc)}
    exported = export_week(conn, data_dir, season=season, week=week or odds.get("week"))
    return {"odds": odds, "stadiums": stadiums, "madden": madden_note, "export": exported}


def _v72_inputs(data_dir, season: int, week: int) -> dict:
    """Time to throw, red-zone shares, last-3-week trends. Safe to skip."""
    try:
        from hub.nfl_v72 import build
        rates = build(season, week, data_dir=data_dir)
        print(
            "v72: "
            f"{len(rates.get('players') or {})} players, "
            f"league TTT {rates.get('league', {}).get('time_to_throw')}, "
            f"missing {rates.get('missing')}"
        )
        return {"rates": rates}
    except Exception as exc:
        print(f"v72 inputs skipped: {type(exc).__name__}: {str(exc)[:200]}")
        return {}

def _v73_inputs(data_dir, season: int, week: int) -> dict:
    try:
        from hub.nfl_v73 import build
        rates = build(season, week, data_dir)
        print(
            "v73 nfllines:",
            (rates.get("counts") or {}),
            "league PBWR", (rates.get("league") or {}).get("pbwr"),
            "missing", rates.get("missing"),
        )
        return {"rates": rates}
    except Exception as exc:
        print(f"v73 inputs failed: {type(exc).__name__}: {str(exc)[:200]}")
        return {"rates": None, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}


def _v76_inputs(data_dir, season: int, week: int) -> dict:
    try:
        from hub.nfl_v76 import build
        rates = build(season, week, data_dir)
        teams = rates.get("teams") or {}
        print(
            "v76 coaches:",
            len(teams), "teams,",
            "coverage years", rates.get("coverage_years"),
            "missing", rates.get("missing"),
        )
        return {"rates": rates}
    except Exception as exc:
        print(f"v76 inputs failed: {type(exc).__name__}: {str(exc)[:200]}")
        return {"rates": None, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}



def _pressure_inputs(data_dir, season: int, week: int) -> dict:
    """Blitz and pressure rates for the engine, weighted by the review verdicts in learning.json."""
    try:
        from hub.learning import load as load_learning
        from hub.pressure_rates import build
        weights = (load_learning().get("sim_factors") or {}).get("weights") or {}
        rates = build(season, week, data_dir=data_dir)
        print(f"pressure rates: {len(rates.get('defense') or {})} defenses, {len(rates.get('quarterbacks') or {})} QBs, missing {rates.get('missing')}")
        return {"rates": rates, "weights": weights}
    except Exception as exc:
        print(f"pressure rates skipped: {type(exc).__name__}: {str(exc)[:200]}")
        return {}


def _unit_inputs(data_dir, season: int, week: int, conn=None) -> dict:
    """Pass rush, coverage, skill, OL and LB blitz rates. Falls back to the last good file."""
    try:
        from hub.nfl_unit_rates import build, edge_sides_from_conn, load_last_good, save_last_good
        sides = {}
        try:
            sides = edge_sides_from_conn(conn) if conn is not None else {}
        except Exception:
            sides = {}
        rates = build(season, week, data_dir=data_dir, edge_sides=sides)
        save_last_good(data_dir, rates)
        src = rates.get("sources") or {}
        print(
            "unit rates: "
            f"{len(rates.get('players') or [])} players, "
            f"{len(rates.get('teams') or {})} teams, "
            f"sources {src}, missing {rates.get('missing')}"
        )
        return {"rates": rates}
    except Exception as exc:
        print(f"unit rates skipped: {type(exc).__name__}: {str(exc)[:200]}")
        try:
            from hub.nfl_unit_rates import load_last_good
            rates = load_last_good(data_dir)
        except Exception:
            rates = None
        if rates:
            print("unit rates: using last-good fallback")
            return {"rates": rates, "fallback": True}
        return {}
