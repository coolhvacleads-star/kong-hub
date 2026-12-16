"""Refresh the public board and write pwa/data. No API keys live in this file."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    mode = args[0] if args else "publish"
    data = ROOT / "data"
    data.mkdir(parents=True, exist_ok=True)
    from hub.db import connect, migrate

    conn = connect(data / "kong.db")
    migrate(conn)
    if mode == "refresh":
        try:
            from hub.live_restore import restore
            print(json.dumps({"live_restore": restore(ROOT / "pwa" / "data")}))
        except Exception as exc:
            print(f"live restore skipped: {type(exc).__name__}")
        _review_step("auto")
        from hub.nfl_center import refresh
        print(json.dumps(refresh(conn, data), default=str)[:2000])
        return 0
    if mode == "light":
        _locker_step()
        _refs_step()
        _model_step()
        from hub.nfl_roll import light_refresh
        print(json.dumps(light_refresh(conn, data), default=str)[:2000])
        _refs_step(assignments_only=True)
        try:
            from hub.nfl_sunday import refresh_weather
            print(json.dumps({"weather": refresh_weather(ROOT / "pwa" / "data", data)}, default=str)[:1500])
        except Exception as exc:
            print(f"weather refresh skipped: {type(exc).__name__}")
        _team_stats_step()
        _matchups_step()
        _review_step("capture")
        return 0
    if mode == "lockerroom":
        from hub.locker_room import publish as publish_locker
        print(json.dumps(publish_locker(ROOT), default=str)[:2000])
        return 0
    if mode == "warroom":
        from hub.warroom import publish_warroom
        print(json.dumps(publish_warroom(ROOT), default=str)[:2000])
        _review_step("capture")
        return 0
    if mode == "postfinal":
        return _postfinal_step(args[1:])
    if mode == "review":
        _review_step("auto")
        return 0
    if mode == "model48":
        from hub.model_v48 import publish as publish_model
        print(json.dumps(publish_model(ROOT), default=str)[:2000])
        return 0
    if mode == "referees":
        from hub.referees import publish as publish_refs
        print(json.dumps(publish_refs(ROOT), default=str)[:2000])
        return 0
    if mode != "publish":
        raise SystemExit("use refresh, light, publish, warroom, lockerroom, referees, model48, or review")
    from hub.nfl_center import refresh
    from hub.nfl_export import publish
    _locker_step()
    _refs_step()
    _model_step()
    refresh(conn, data)
    print(json.dumps(publish(conn, data), default=str)[:2000])
    _refs_step(assignments_only=True)
    _team_stats_step()
    _matchups_step()
    _review_step("capture")
    return 0


def _matchups_step() -> None:
    """Juicy Matchup edges (pwa/data/matchups.json). Informational; never fails the publish."""
    try:
        from hub.matchup_edges import publish as publish_matchups
        print(json.dumps({"matchups": publish_matchups(ROOT)}, default=str)[:600])
    except Exception as exc:
        print(f"matchups skipped: {type(exc).__name__}: {str(exc)[:200]}")


def _team_stats_step() -> None:
    """Season team offense/defense totals for the matchup view. Never fails the publish."""
    try:
        from hub.team_stats import publish_team_stats
        print(json.dumps({"team_stats": publish_team_stats(ROOT / "data", ROOT / "pwa" / "data")}, default=str)[:1200])
    except Exception as exc:
        print(f"team stats skipped: {type(exc).__name__}: {exc}")


def _locker_step() -> None:
    """Beat notes and practice reports. Never fails the publish.

    The dedicated workflow step usually writes this first. Skip a rerun when
    the file is less than 30 minutes old so publish does not fetch twice.
    """
    try:
        path = ROOT / "pwa" / "data" / "locker-room.json"
        if path.exists():
            import time
            age = time.time() - path.stat().st_mtime
            if age < 30 * 60:
                print(f"locker room already fresh ({int(age)}s); skip rerun")
                return
        from hub.locker_room import publish as publish_locker
        print(json.dumps({"locker_room": publish_locker(ROOT)}, default=str)[:1200])
    except Exception as exc:
        print(f"locker room skipped: {type(exc).__name__}: {str(exc)[:200]}")


def _model_step() -> None:
    """v48 practice grades, key numbers and team EPA. Skip when the workflow step just wrote it."""
    try:
        import time
        path = ROOT / "pwa" / "data" / "model-v48.json"
        if path.exists() and time.time() - path.stat().st_mtime < 1800:
            return
        from hub.model_v48 import publish as publish_model
        print(json.dumps(publish_model(ROOT), default=str)[:1500])
    except Exception as exc:
        print(f"model v48 skipped: {type(exc).__name__}: {str(exc)[:200]}")


def _refs_step(*, assignments_only: bool = False) -> None:
    """Referee profiles and week assignments. Never fails the publish.

    Skip the heavy nflverse profile rebuild when the file is less than 12
    hours old, but always refresh this week's Football Zebras assignments
    so a week rollover or a midweek crew post is not stuck on last week.
    """
    try:
        from hub.referees import publish as publish_refs
        path = ROOT / "pwa" / "data" / "referees.json"
        only = assignments_only
        if not only and path.exists():
            import time
            try:
                existing = json.loads(path.read_text())
            except Exception:
                existing = {}
            age = time.time() - path.stat().st_mtime
            if existing.get("refs") and age < 12 * 60 * 60:
                only = True
                print(f"referee profiles fresh ({int(age)}s); refresh assignments only")
        print(json.dumps({"referees": publish_refs(ROOT, assignments_only=only)}, default=str)[:1200])
    except Exception as exc:
        print(f"referees skipped: {type(exc).__name__}: {str(exc)[:200]}")


def _postfinal_step(args: list[str]) -> int:
    """Settle, review, refit weights and re-decide picks after a game goes final. Needs the live data under pwa/data."""
    import os
    try:
        from hub.live_restore import restore
        print(json.dumps({"live_restore": restore(ROOT / "pwa" / "data")}, default=str)[:600])
    except Exception as exc:
        print(f"live restore skipped: {type(exc).__name__}")
    from hub import postfinal
    replay = [x for x in (os.environ.get("POSTFINAL_REPLAY", "") or "").replace(",", " ").split() if x]
    force = os.environ.get("POSTFINAL_FORCE", "") == "true" or "--force" in args
    result = postfinal.process(ROOT / "pwa" / "data", replay=replay, force=force)
    print(json.dumps({"postfinal": result}, default=str)[:3000])
    _learning_step()
    try:
        from hub import data_store
        print(json.dumps({"kong_data_save": data_store.save(ROOT / "pwa" / "data", "Save hub stats after a final")}, default=str)[:600])
    except Exception as exc:
        print(f"kong-data save skipped: {type(exc).__name__}: {str(exc)[:200]}")
    return 0


def _learning_step() -> None:
    """Refit persona weights from every graded week, then rewrite the walk-forward backtest and CLV report.

    Runs after every weekly review and every post-final update, so grading -> weights -> backtest never stalls.
    Never fails the publish.
    """
    pwa_data = ROOT / "pwa" / "data"
    try:
        from hub.war_learning import refit_if_stale
        print(json.dumps({"persona_grades": refit_if_stale(pwa_data)}, default=str)[:600])
    except Exception as exc:
        print(f"persona grades skipped: {type(exc).__name__}: {str(exc)[:200]}")
    try:
        from hub.war_learning import refresh
        print(json.dumps({"war_learning": refresh(pwa_data)}, default=str)[:1200])
    except Exception as exc:
        print(f"war learning skipped: {type(exc).__name__}: {str(exc)[:200]}")


def _review_step(kind: str) -> None:
    """Weekly review bookkeeping. Never fails the publish."""
    try:
        from hub.bot_parlays import refresh_board
        print(json.dumps({"bot_parlays_graded": refresh_board(ROOT / "pwa" / "data")}, default=str)[:600])
    except Exception as exc:
        print(f"bot parlay grading skipped: {type(exc).__name__}: {str(exc)[:200]}")
    try:
        from hub import weekly_review
        pwa_data = ROOT / "pwa" / "data"
        result = weekly_review.capture(pwa_data) if kind == "capture" else weekly_review.auto(pwa_data)
        print(json.dumps({"review_" + kind: result}, default=str)[:1000])
    except Exception as exc:
        print(f"review {kind} skipped: {type(exc).__name__}: {str(exc)[:200]}")
    _learning_step()
    try:
        from hub import data_store
        print(json.dumps({"kong_data_save": data_store.save(ROOT / "pwa" / "data", f"Save hub stats after {kind}")}, default=str)[:600])
    except Exception as exc:
        print(f"kong-data save skipped: {type(exc).__name__}: {str(exc)[:200]}")


if __name__ == "__main__":
    raise SystemExit(main())
