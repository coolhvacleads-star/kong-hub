"""Bot Parlay Contest: every War Room persona plus Kong builds its best 3-leg same-game
parlay per game, in its own style. Overs only (Nick dislikes unders). Entries lock at
kickoff, get graded from ESPN box scores, and feed a hits/units leaderboard.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_NAME = "bot-parlays-log.json"
ENTRANTS = {
    "professor": {"name": "The Professor", "icon": "🎓", "style": "highest sim hit rate"},
    "alpha": {"name": "Big Buck Hunter", "icon": "🦌", "style": "hunts trophy alts and rides the hot hands"},
    "actuary": {"name": "The Actuary", "icon": "🧮", "style": "prices the floor, volume legs"},
    "coordinator": {"name": "The Coordinator", "icon": "🏈", "style": "game script"},
    "nick_notes": {"name": "Nick's Notes", "icon": "🧠", "style": "Nick's notes + soft matchups"},
    "kong": {"name": "KONG", "icon": "🦍", "style": "built to beat the field"},
}
QB_FORM_STATS = {"pass_yds", "completions"}
QB_MIN_ATT = 10  # a quarterback week only counts as form when he really played (a backup's 0-for-1 or mop-up week is not his level)
FORM_COL = {"pass_yds": "pass_yards", "completions": "completions", "rush_yds": "rush_yards", "rush_att": "carries",
            "receptions": "receptions", "rec_yds": "rec_yards"}
DVP_GROUP = {"rec_yds": {"WR": "WR_REC", "TE": "TE_REC", "RB": "RB_REC"}, "receptions": {"WR": "WR_REC", "TE": "TE_REC", "RB": "RB_REC"},
             "rush_yds": {"RB": "RB_RUSH"}, "rush_att": {"RB": "RB_RUSH"}, "pass_yds": {"QB": "QB_PASS"}, "completions": {"QB": "QB_PASS"}}
VOLUME = {"completions", "receptions", "rush_att"}
YARD_FLOOR = {"rec_yds": 14.5, "rush_yds": 19.5, "pass_yds": 150.0, "receptions": 1.5, "rush_att": 5.5, "completions": 12.5}
MAX_LEG_USE = 2  # one leg can appear in at most two entries, so the contest stays a contest


def _dec(price) -> float:
    p = float(price)
    return 1.0 + (p / 100.0 if p > 0 else 100.0 / abs(p))


def _american(dec: float) -> int:
    return int(round((dec - 1.0) * 100)) if dec >= 2.0 else int(round(-100.0 / (dec - 1.0)))


def _implied(price) -> float:
    return 1.0 / _dec(price)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _p_over(q, line):
    from hub.weekly_review import p_over_from_q
    return p_over_from_q(q, line)


def load_form(season: int, week: int, db_path: Path | None = None) -> dict:
    """{player_name: {stat: (last3_avg, season_avg, games)}} from nfl_player_weeks."""
    db_path = db_path or ROOT / "data" / "kong.db"
    out: dict = {}
    if not Path(db_path).exists():
        return out
    try:
        conn = sqlite3.connect(str(db_path))
        extra = ["pass_attempts"]
        cols = ", ".join(sorted(set(FORM_COL.values()) | set(extra)))
        rows = conn.execute(f"SELECT player_name, week, {cols} FROM nfl_player_weeks WHERE season=? AND week<? ORDER BY week",
                            (int(season), int(week))).fetchall()
        names = ["player_name", "week"] + sorted(set(FORM_COL.values()) | set(extra))
        by: dict = {}
        for row in rows:
            rec = dict(zip(names, row))
            by.setdefault(rec["player_name"], {})[rec["week"]] = rec
        for name, weeks in by.items():
            ordered = [weeks[w] for w in sorted(weeks)]
            out[name] = {}
            for stat, col in FORM_COL.items():
                weeks_used = [r for r in ordered if float(r.get("pass_attempts") or 0.0) >= QB_MIN_ATT] if stat in QB_FORM_STATS else ordered
                vals = [float(r[col] or 0.0) for r in weeks_used]
                if len(vals) >= 4:
                    out[name][stat] = (sum(vals[-3:]) / 3.0, sum(vals) / len(vals), len(vals))
        conn.close()
    except Exception as exc:
        print(f"bot parlays form skipped: {type(exc).__name__}")
    return out


FORM_FILE = "bot-form.json"


def _save_form(data_dir: Path, season, week, form: dict) -> None:
    """Keep the last full run's hot/cold form so a post-final refresh (no database) rebuilds the same parlays."""
    try:
        (Path(data_dir) / FORM_FILE).write_text(json.dumps({"season": season, "week": week, "form": {n: {k: list(v) for k, v in st.items()} for n, st in form.items()}}, separators=(",", ":")))
    except OSError:
        pass


def _saved_form(data_dir: Path, season, week) -> dict:
    blob = _read(Path(data_dir) / FORM_FILE, {}) or {}
    if blob.get("season") != season or blob.get("week") != week:
        return {}
    return {n: {k: tuple(v) for k, v in st.items()} for n, st in (blob.get("form") or {}).items()}


def _form_tag(form: dict, name: str, stat: str) -> dict | None:
    row = (form.get(name) or {}).get(stat)
    if not row:
        return None
    l3, season, games = row
    ratio = l3 / season if season else 1.0
    tag = "hot" if ratio >= 1.2 else "cold" if ratio <= 0.8 else "steady"
    return {"l3": round(l3, 1), "season": round(season, 1), "ratio": round(ratio, 2), "tag": tag, "games": games}


def _best_over(block: dict):
    """Line-shop the over across books on the same line (DK and FD when both post)."""
    line = block.get("line")
    best = (block.get("over"), (block.get("best_book") or block.get("book") or "DK"), block.get("under"))
    for book, row in (block.get("books") or {}).items():
        if row.get("line") == line and row.get("over") is not None and (best[0] is None or _dec(row["over"]) > _dec(best[0])):
            best = (row["over"], book.upper(), row.get("under"))
    return best


def candidates(payload: dict, game: dict, form: dict, dvp: dict, notes) -> list[dict]:
    out = []
    for player in payload.get("players") or []:
        if player.get("game") != game["id"] or player.get("out") is True:
            continue
        if str(player.get("injury_status") or "").upper() in {"Q", "QUESTIONABLE", "D", "DOUBTFUL", "O", "OUT"}:
            continue
        for stat, block in (player.get("stats") or {}).items():
            if stat not in FORM_COL or block.get("line") is None or not block.get("q"):
                continue
            line = float(block["line"])
            if line < YARD_FLOOR.get(stat, 0.5):
                continue
            price, book, under = _best_over(block)
            if price is None or float(price) > 250 or float(price) < -250:
                continue
            p_sim = _p_over(block["q"], line)
            if p_sim is None:
                continue
            p_sim = min(float(p_sim), 0.80)
            if under is not None:
                a, b = _implied(price), _implied(under)
                market = a / (a + b)
            else:
                market = _implied(price) * 0.955
            p = 0.65 * p_sim + 0.35 * market
            pos = player.get("pos")
            group = (DVP_GROUP.get(stat) or {}).get(pos)
            opp = player.get("opp") or (game["home"] if player.get("team") == game["away"] else game["away"])
            dvp_row = None
            if group and dvp:
                row = ((dvp.get("teams") or {}).get(opp) or {}).get(group)
                if row:
                    dvp_row = {"opp": opp, "group": group, "rank": row.get("rank"), "note": row.get("note")}
            tag = None
            if notes is not None:
                try:
                    entry = notes.lookup_player(player["name"], player.get("team"))
                    tag = (entry or {}).get("tag")
                except Exception:
                    tag = None
            out.append({
                "player": player["name"], "team": player.get("team"), "pos": pos, "stat": stat, "side": "over",
                "line": line, "price": int(float(price)), "book": book, "sim_mean": round(float(block.get("mean") or 0), 1),
                "p_sim": round(p_sim, 3), "p": round(p, 3), "ev": round(p * _dec(price) - 1.0, 3),
                "form": _form_tag(form, player["name"], stat), "dvp": dvp_row, "note_tag": tag,
                "espn_id": player.get("espn_id"),
            })
    return out


def _hot(c) -> float:
    f = c.get("form") or {}
    return max(-0.3, min(0.6, (f.get("ratio") or 1.0) - 1.0))


def _soft(c) -> bool:
    return bool(c.get("dvp") and (c["dvp"].get("rank") or 99) <= 8)


def _faded(c) -> bool:
    return c.get("note_tag") in {"fade", "no-trust", "downgrade", "low_trust"}


def _score(entrant: str, c: dict, game: dict) -> float | None:
    if c["p"] < 0.45:
        return None
    if entrant == "professor":
        return c["p"]
    if entrant == "alpha":
        if (c.get("form") or {}).get("tag") == "cold":
            return None
        return c["p"] + 0.30 * _hot(c) + (0.02 if c["stat"] in {"pass_yds", "rec_yds"} else 0.0)
    if entrant == "actuary":
        if c["p"] < 0.52:
            return None
        return c["ev"] + (0.08 if c["stat"] in VOLUME else 0.0) - (0.03 if (c.get("form") or {}).get("tag") == "hot" else 0.0)
    if entrant == "coordinator":
        spread = game.get("home_spread") if game.get("home_spread") is not None else game.get("spread")
        try:
            spread = float(spread)
        except (TypeError, ValueError):
            spread = 0.0
        fav = game["home"] if spread < 0 else game["away"] if spread > 0 else None
        bonus = 0.0
        if fav:
            if c["team"] == fav and c["stat"] in {"rush_yds", "rush_att"}:
                bonus = 0.05
            elif c["team"] != fav and c["stat"] in {"pass_yds", "completions", "rec_yds", "receptions"}:
                bonus = 0.04
        return c["p"] + bonus
    if entrant == "nick_notes":
        if _faded(c):
            return None
        bonus = (0.06 if c.get("note_tag") == "trust" else 0.0) + (0.04 if _soft(c) else 0.0)
        if bonus <= 0:
            return None
        return c["p"] + bonus
    if entrant == "kong":
        if _faded(c):
            return None
        return c["ev"] + 0.02 * (1 if (c.get("form") or {}).get("tag") == "hot" else 0) + 0.02 * _soft(c)
    return None


def _pack(legs: list[dict]) -> dict:
    dec = 1.0
    p = 1.0
    for leg in legs:
        dec *= _dec(leg["price"])
        p *= leg["p"]
    return {"price": _american(dec), "decimal": round(dec, 3), "p_indep": round(p, 4), "ev": round(p * dec - 1.0, 3)}


def _why(entrant: str, legs: list[dict]) -> str:
    hot = [l["player"] for l in legs if (l.get("form") or {}).get("tag") == "hot"]
    soft = [l["dvp"]["note"] for l in legs if _soft(l)]
    base = {
        "professor": "three overs where the sim clears the line by the most",
        "alpha": "hunts the heat" + (f" ({', '.join(hot)} hot)" if hot else ""),
        "actuary": "low-variance volume legs, each priced above its floor",
        "coordinator": "built on the spread's game script",
        "nick_notes": "Nick's trusted players and the softest matchups, his fades left out",
        "kong": "max EV stack across the board, fades out",
    }[entrant]
    return base + (f"; {soft[0]}" if soft else "")


def build_game(entrant: str, cands: list[dict], game: dict, taken: set, used: dict | None = None) -> dict | None:
    used = {} if used is None else used
    scored = [(s, c) for c in cands if used.get(c["player"] + "|" + c["stat"], 0) < MAX_LEG_USE and (s := _score(entrant, c, game)) is not None]
    scored.sort(key=lambda x: -x[0])
    pool = [c for _, c in scored[:9]]
    best = None
    for combo in combinations(pool, 3):
        if len({c["player"] for c in combo}) < 3:
            continue
        key = tuple(sorted(c["player"] + "|" + c["stat"] for c in combo))
        if key in taken:
            continue
        total = sum(_score(entrant, c, game) for c in combo)
        if best is None or total > best[0]:
            best = (total, combo, key)
    if best is None:
        return None
    legs = [dict(c) for c in best[1]]
    taken.add(best[2])
    for c in legs:
        used[c["player"] + "|" + c["stat"]] = used.get(c["player"] + "|" + c["stat"], 0) + 1
    return {"entrant": entrant, **ENTRANTS[entrant], "legs": legs, **_pack(legs), "why": _why(entrant, legs)}


def fallback_singles(entrant: str, cands: list[dict], game: dict) -> dict | None:
    """No 3-leg parlay for this style: post the 1 or 2 single overs the style still rates playable (Nick, 12/16).

    Same scoring rules as the parlay (so Nick's Notes stays overs only and skips its fades). A bet must be at least a
    coin flip for the style's blended hit chance, and two singles never share a player. MAX_LEG_USE is ignored here:
    it only keeps the 3-leg contest varied.
    """
    def rate(c):
        sc = _score(entrant, c, game)
        if sc is None and entrant == "nick_notes" and not _faded(c):
            # No trusted player or soft matchup in this game: still post its best non-faded overs (overs only).
            sc = c["p"]
        return sc
    scored = [(sc, c) for c in cands if (sc := rate(c)) is not None and c["p"] >= 0.50]
    scored.sort(key=lambda x: -x[0])
    picks: list[dict] = []
    for _, c in scored:
        if any(c["player"] == q["player"] for q in picks):
            continue
        picks.append(c)
        if len(picks) == 2:
            break
    if not picks:
        return None
    legs = [dict(c) for c in picks]
    n = len(legs)
    return {"entrant": entrant, **ENTRANTS[entrant], "legs": legs, "singles": True, "n_singles": n,
            **_pack(legs),
            "why": "No 3-leg parlay for this style here, so " + ("this is the single bet" if n == 1 else "these are the 2 single bets") + " it sees cashing."}


def build(payload: dict, data_dir: Path, *, form: dict | None = None, now: datetime | None = None) -> dict:
    now = now or _now()
    season, week = payload.get("season"), payload.get("week")
    if form is None:
        form = load_form(season, week)
        if form:
            _save_form(Path(data_dir), season, week, form)
        else:
            form = _saved_form(Path(data_dir), season, week)
    dvp = {}
    try:
        dvp = json.loads((Path(data_dir) / "dvp.json").read_text())
    except Exception:
        pass
    try:
        from hub import nick_notes as notes
    except Exception:
        notes = None
    games = {}
    for game in payload.get("games") or []:
        if game.get("completed"):
            continue
        cands = candidates(payload, game, form, dvp, notes)
        taken: set = set()
        used: dict = {}
        entries = {}
        for entrant in ["nick_notes", "professor", "alpha", "actuary", "coordinator", "kong"]:
            built = build_game(entrant, cands, game, taken, used) or fallback_singles(entrant, cands, game)
            entries[entrant] = built or {"entrant": entrant, **ENTRANTS[entrant], "skip": "no qualifying overs for this style"}
        entries = {k: entries[k] for k in ENTRANTS}
        games[game["id"]] = {"game": game["id"], "kickoff": game.get("kickoff"), "kickoff_ct": game.get("kickoff_ct"),
                             "day": game.get("day"), "entries": entries}
    return {"season": season, "week": week, "generated_at": _stamp(now), "games": games,
            "note": "Overs only. Price multiplies the legs; a real same-game parlay prices lower when legs are correlated."}


# ---------- ledger ----------
def _read(path: Path, default):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def record(data_dir: Path, built: dict, *, now: datetime | None = None) -> dict:
    """Upsert entries until kickoff, then they are locked."""
    now = now or _now()
    path = Path(data_dir) / LOG_NAME
    log = _read(path, {"entries": []})
    index = {e["key"]: e for e in log.get("entries") or []}
    added = 0
    for gid, game in (built.get("games") or {}).items():
        kick = game.get("kickoff")
        started = bool(kick) and datetime.fromisoformat(kick.replace("Z", "+00:00")) <= now
        for entrant, entry in game["entries"].items():
            if entry.get("skip"):
                continue
            key = f"{built['season']}-{built['week']}-{gid}-{entrant}"
            if key in index and (started or index[key].get("result")):
                continue
            if started:
                continue
            index[key] = {"key": key, "season": built["season"], "week": built["week"], "game": gid, "kickoff": kick,
                          "entrant": entrant, "legs": entry["legs"], "price": entry["price"], "p_indep": entry["p_indep"],
                          **({"singles": True} if entry.get("singles") else {}),
                          "ev": entry["ev"], "why": entry.get("why"), "logged_at": _stamp(now)}
            added += 1
    log["entries"] = sorted(index.values(), key=lambda e: (e["season"], e["week"], e.get("kickoff") or "", e["game"], e["entrant"]))
    path.write_text(json.dumps(log, separators=(",", ":")))
    return {"logged": added, "total": len(log["entries"])}


def grade(data_dir: Path, *, now: datetime | None = None, box_fn=None, finals: dict | None = None, min_age: float = 3.5 * 3600) -> dict:
    """Grade finished games from ESPN box scores (same grader as the weekly review).

    finals ({"season", "week", "events": {game_key: espn_event_id}}) lets the post-final job pass the games ESPN already
    lists as official finals, with min_age=0, so a game settles the minute it ends. Only final games are ever graded.
    """
    from hub import weekly_review as wr
    now = now or _now()
    path = Path(data_dir) / LOG_NAME
    log = _read(path, {"entries": []})
    pending = [e for e in log.get("entries") or [] if not e.get("result") and e.get("kickoff")
               and (now - datetime.fromisoformat(e["kickoff"].replace("Z", "+00:00"))).total_seconds() > min_age]
    graded = 0
    for season, week in sorted({(e["season"], e["week"]) for e in pending}):
        if finals is not None:
            if (int(season), int(week)) != (int(finals["season"]), int(finals["week"])):
                continue
            board = {"kick": {k: None for k in finals["events"]}, "events": list(finals["events"].values()), "states": {k: "post" for k in finals["events"]}}
        else:
            try:
                board = wr.scoreboard(int(season), int(week))
            except Exception as exc:
                print(f"bot parlay grade scoreboard skipped: {type(exc).__name__}")
                continue
        keys = list(board["kick"].keys())
        want = {e["game"] for e in pending if (e["season"], e["week"]) == (season, week)}
        events = [board["events"][i] for i, key in enumerate(keys) if key in want and board["states"].get(key) == "post"]
        if not events:
            continue
        box = (box_fn or wr.box_scores)(events)
        grader = wr.Grader(box)
        done_games = set(box["games"].keys())
        for entry in pending:
            if (entry["season"], entry["week"]) != (season, week) or entry["game"] not in done_games:
                continue
            parlay = {"legs": [dict(l) for l in entry["legs"]], "price": entry["price"], "stake": 1.0}
            grader.parlay(parlay)
            entry["legs"] = parlay["legs"]
            if entry.get("singles"):
                # Singles are graded one bet at a time, 1u flat each; units are the sum across them.
                from hub.weekly_review import profit
                units = 0.0
                graded_legs = 0
                for leg in parlay["legs"]:
                    res = leg.get("result") if leg.get("result") in ("win", "loss", "push") else None
                    u = profit(leg.get("price"), res, 1.0) if res else None
                    if u is not None:
                        units += u
                        graded_legs += 1
                hits = sum(1 for l in parlay["legs"] if l.get("result") == "win")
                entry["result"] = parlay["result"] if not graded_legs else ("win" if hits == graded_legs else "loss" if hits == 0 else "split")
                entry["units"] = round(units, 3) if graded_legs else None
            else:
                entry["result"] = parlay["result"]
                entry["units"] = parlay.get("units_flat")
            entry["legs_hit"] = sum(1 for l in parlay["legs"] if l.get("result") == "win")
            entry["graded_at"] = _stamp(now)
            graded += 1
    path.write_text(json.dumps(log, separators=(",", ":")))
    return {"graded": graded, "pending": len(pending) - graded}


def leaderboard(data_dir: Path) -> list[dict]:
    log = _read(Path(data_dir) / LOG_NAME, {"entries": []})
    rows = {k: {"entrant": k, **ENTRANTS[k], "entries": 0, "graded": 0, "wins": 0, "legs_hit": 0, "legs": 0, "units": 0.0, "pending": 0}
            for k in ENTRANTS}
    for e in log.get("entries") or []:
        row = rows.get(e["entrant"])
        if row is None:
            continue
        row["entries"] += 1
        if e.get("result") in ("win", "loss"):
            row["graded"] += 1
            row["wins"] += e["result"] == "win"
            row["legs_hit"] += int(e.get("legs_hit") or 0)
            row["legs"] += len(e.get("legs") or [])
            row["units"] = round(row["units"] + float(e.get("units") or 0.0), 2)
        elif not e.get("result"):
            row["pending"] += 1
    return sorted(rows.values(), key=lambda r: (-r["units"], -r["wins"], -r["legs_hit"]))


def _show_locked(built: dict, data_dir: Path) -> None:
    """Once a game kicks off, the card shows the entries that were logged (and graded), not a rebuild."""
    log = _read(Path(data_dir) / LOG_NAME, {"entries": []})
    locked: dict = {}
    for e in log.get("entries") or []:
        if e.get("season") == built.get("season") and e.get("week") == built.get("week"):
            locked.setdefault(e["game"], {})[e["entrant"]] = e
    now = _now()
    for gid, game in (built.get("games") or {}).items():
        kick = game.get("kickoff")
        if not kick or datetime.fromisoformat(kick.replace("Z", "+00:00")) > now or gid not in locked:
            continue
        for entrant, e in locked[gid].items():
            game["entries"][entrant] = {"entrant": entrant, **ENTRANTS.get(entrant, {}), "legs": e["legs"], "price": e["price"],
                                        "p_indep": e.get("p_indep"), "ev": e.get("ev"), "why": e.get("why"),
                                        "result": e.get("result"), "units": e.get("units"), "locked": True}
    # Finished games drop out of the payload; keep this week's graded cards visible.
    for gid, entries in locked.items():
        if gid in built["games"]:
            continue
        built["games"][gid] = {"game": gid, "kickoff": next(iter(entries.values())).get("kickoff"), "kickoff_ct": "final",
                               "entries": {k: {"entrant": k, **ENTRANTS.get(k, {}), "legs": e["legs"], "price": e["price"],
                                               "p_indep": e.get("p_indep"), "why": e.get("why"), "result": e.get("result"),
                                               "units": e.get("units"), "locked": True} for k, e in entries.items()}}


def attach(document: dict, payload: dict, data_dir: Path) -> None:
    """Build, log and attach the contest block to warroom.json. Never fails the card."""
    try:
        built = build(payload, data_dir)
        record(data_dir, built)
        _show_locked(built, data_dir)
        built["leaderboard"] = leaderboard(data_dir)
        document["bot_parlays"] = built
    except Exception as exc:
        print(f"bot parlays failed: {type(exc).__name__}: {str(exc)[:200]}")
        try:
            document["bot_parlays"] = {"error": type(exc).__name__, "games": {}, "leaderboard": leaderboard(data_dir)}
        except Exception:
            pass


def refresh_board(data_dir: Path) -> dict:
    """Grade, then rewrite the leaderboard inside warroom.json (used by the light runs)."""
    result = grade(data_dir)
    path = Path(data_dir) / "warroom.json"
    doc = _read(path, None)
    if isinstance(doc, dict):
        block = doc.get("bot_parlays") or {"games": {}}
        block["leaderboard"] = leaderboard(data_dir)
        if block.get("season") is not None:
            _show_locked(block, data_dir)
        doc["bot_parlays"] = block
        path.write_text(json.dumps(doc, separators=(",", ":")))
    return result
