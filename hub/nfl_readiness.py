"""Hard checks for the published week file and the browser sim."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

GHOST = re.compile(r"^[A-Z]\.[A-Za-z][A-Za-z'\-]*$")
ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "pwa" / "sim-engine.js"


def readiness_errors(payload: dict, *, sims: bool = True) -> list[str]:
    errors = _json_errors(payload)
    if sims:
        errors.extend(_sim_errors(payload))
    return errors


def _started(game: dict) -> bool:
    state = str(game.get("status_state") or "").strip().lower()
    return state != "pre" if state else bool(game.get("completed"))


def _json_errors(payload: dict) -> list[str]:
    errors = []
    week9 = int(payload.get("week") or 9) == 9
    sunday = {game["id"] for game in payload.get("games") or [] if game.get("day") == "sunday"}
    if week9:
        gainwells = [player for player in payload.get("players") or [] if "gainwell" in player["name"].lower()]
        kenneth = [player for player in gainwells if player["name"] == "Kenneth Gainwell" and player.get("team") == "TB"]
        if len(kenneth) != 1:
            errors.append(f"Kenneth Gainwell count is {len(kenneth)}")
        else:
            stats = kenneth[0].get("stats") or {}
            carries = stats.get("rush_att", {}).get("mean") or 0
            yards = stats.get("rush_yds", {}).get("mean") or 0
            irving = next((player for player in payload.get("players") or [] if player["name"] == "Bucky Irving" and player.get("team") == "TB"), None)
            irving_yards = ((irving or {}).get("stats") or {}).get("rush_yds", {}).get("mean") or 0
            if yards < 8 or yards >= irving_yards or irving_yards < 50:
                errors.append(f"TB rush role Irving {irving_yards} / Gainwell {carries} car {yards} yds")
        if any(player["name"] == "K.Gainwell" for player in payload.get("players") or []):
            errors.append("K.Gainwell ghost is on the board")
        for player in payload.get("players") or []:
            if player.get("game") != "JAX@BAL":
                continue
            for block in (player.get("stats") or {}).values():
                if block.get("board"):
                    errors.append("completed JAX@BAL prop is on the board")
                    break
    # v57: games already kicked off or final are off the board, so their projections cannot fail a publish.
    started = {game["id"] for game in payload.get("games") or [] if _started(game)}
    for player in payload.get("players") or []:
        if GHOST.match(player.get("name") or ""):
            errors.append(f"ghost name {player['name']}")
            break
        if player.get("game") in started:
            continue
        for stat, cap in (("rush_att", 23.0), ("rush_yds", 108.0), ("rec_yds", 112.0)):
            blk = (player.get("stats") or {}).get(stat, {})
            # v48: yards are right-skewed, so the sanity caps judge the median (the old mean-centered draw).
            q = blk.get("q") or []
            value = q[50] if len(q) > 50 else blk.get("mean")
            if value is not None and value > cap:
                errors.append(f"{player['name']} {stat} {value} over {cap}")
        if not week9 or player.get("game") not in sunday or player.get("pos") != "QB":
            continue
        att = (player.get("stats") or {}).get("pass_att", {}).get("mean")
        pq = ((player.get("stats") or {}).get("pass_yds", {}).get("q")) or []
        yards = pq[50] if len(pq) > 50 else (player.get("stats") or {}).get("pass_yds", {}).get("mean")
        if att is None:
            continue
        if not 22 <= att <= 41 or not 150 <= yards <= 315:
            errors.append(f"{player['name']} pass line {att} att / {yards} yds")
        if player["name"] == "Joe Milton" and yards >= 225:
            errors.append(f"Joe Milton pass yards {yards}")
    if week9:
        jsn = [player for player in payload.get("players") or [] if player["name"] == "Jaxon Smith-Njigba" and player.get("team") == "SEA"]
        if not jsn or (jsn[0].get("stats") or {}).get("rec_yds", {}).get("mean", 0) < 62:
            errors.append("Jaxon Smith-Njigba rec yards are below 62")
    for game in payload.get("games") or []:
        if game.get("day") != "sunday":
            continue
        engine = game.get("engine") or {}
        for side in (engine.get("away"), engine.get("home")):
            if not side:
                errors.append(f"{game['id']} missing lineup")
                continue
            catchers = [row for row in side.get("players") or [] if row.get("pos") != "QB" and row.get("status") != "out"]
            if not any((row.get("pos") in {"WR", "TE", "RB"}) for row in catchers):
                errors.append(f"{side.get('team')} has no pass catchers")
            for row in side.get("players") or []:
                if GHOST.match(row.get("name") or ""):
                    errors.append(f"ghost {row['name']} on {side.get('team')}")
    for player in payload.get("players") or []:
        block = (player.get("stats") or {}).get("anytime_td") or {}
        if block.get("board_side") == "under":
            errors.append(f"anytime under {player['name']}")
            break
    return errors[:40]


def _sim_errors(payload: dict) -> list[str]:
    if int(payload.get("week") or 9) != 9:
        return []
    sunday = [game for game in payload.get("games") or [] if game.get("day") == "sunday" and game.get("engine")]
    if not sunday or not ENGINE.exists():
        return ["sunday sim specs missing"]
    script = r"""
const fs = require("fs");
const {simulateMatchup} = require(process.argv[2]);
const games = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const out = [];
for (const game of games) {
  const spec = game.engine;
  const sim = simulateMatchup(spec, 5000, 11);
  const homeFav = (spec.homeSpread || 0) < -2.5;
  const awayFav = (spec.homeSpread || 0) > 2.5;
  const qb = (box, team) => box.players.filter(p => p.pos === "QB" && p.att >= 5).sort((a,b) => b.att - a.att)[0];
    const roster = sim.away.players.concat(sim.home.players);
    const hot = roster.filter(p => p.carries > 23 || p.rushYds > 108 || p.recYds > 112).map(p => ({ name: p.name, carries: p.carries, rushYds: p.rushYds, recYds: p.recYds }));
    const jsn = roster.find(p => p.name === "Jaxon Smith-Njigba");
    out.push({
    id: game.id,
    total: sim.total,
    vegas: spec.total,
    homeWin: sim.homeWin,
    homeFav, awayFav,
    awayQb: qb(sim.away),
    homeQb: qb(sim.home),
    catch: Math.max(...sim.away.players.concat(sim.home.players).filter(p => p.pos !== "QB").map(p => p.recYds), 0),
    jsn: jsn ? jsn.recYds : null,
    hot,
  });
}
const toggles = [];
for (const id of ["TB@CHI", "NYJ@KC", "DAL@IND"]) {
  const game = games.find(g => g.id === id);
  if (!game) continue;
  const base = simulateMatchup(game.engine, 4000, 5);
  const spec = JSON.parse(JSON.stringify(game.engine));
  const side = spec.home;
  const starter = (side.players || []).filter(p => p.pos === "QB").sort((a,b) => a.depth - b.depth)[0];
  if (!starter) continue;
  starter.status = "out";
  starter.forcedOut = true;
  const alt = simulateMatchup(spec, 4000, 5);
  toggles.push({ id, base: base.home.score, alt: alt.home.score, baseWin: base.homeWin, altWin: alt.homeWin });
}
process.stdout.write(JSON.stringify({ games: out, toggles }));
"""
    blob = [{"id": game["id"], "engine": game["engine"]} for game in sunday]
    path = Path("/tmp/kong-sunday-specs.json")
    path.write_text(json.dumps(blob), encoding="utf-8")
    runner = Path("/tmp/kong-simcheck.js")
    runner.write_text(script, encoding="utf-8")
    completed = subprocess.run(["node", str(runner), str(ENGINE), str(path)], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        return ["sim engine failed: " + (completed.stderr or completed.stdout)[-400:]]
    report = json.loads(completed.stdout)
    errors = []
    for game in report["games"]:
        if game["vegas"] is None or abs(game["total"] - game["vegas"]) > 3:
            errors.append(f"{game['id']} total {game['total']:.1f} vs vegas {game['vegas']}")
        if game["homeFav"] and game["homeWin"] <= 0.53:
            errors.append(f"{game['id']} home favorite win {game['homeWin']:.2f}")
        if game["awayFav"] and (1 - game["homeWin"]) <= 0.53:
            errors.append(f"{game['id']} away favorite win {1 - game['homeWin']:.2f}")
        if game["id"] == "NYG@PHI" and (1 - game["homeWin"]) <= 0.55:
            errors.append(f"NYG win {1 - game['homeWin']:.2f}")
        for qb in (game["awayQb"], game["homeQb"]):
            if not qb:
                continue
            if not 22 <= qb["att"] <= 41 or not 150 <= qb["passYds"] <= 315:
                errors.append(f"{qb['name']} sim {qb['att']:.1f} att / {qb['passYds']:.1f} yds")
            if qb["name"] == "Joe Milton" and qb["passYds"] >= 225:
                errors.append(f"Joe Milton sim yards {qb['passYds']:.1f}")
        if game["catch"] < 48:
            errors.append(f"{game['id']} no catcher at 48 yards")
        if game.get("jsn") is not None and game["jsn"] < 62:
            errors.append(f"JSN sim rec yards {game['jsn']:.1f}")
        for hot in game.get("hot") or []:
            errors.append(f"{hot['name']} sim rush {hot['carries']:.1f} / {hot['rushYds']:.1f} rec {hot['recYds']:.1f}")
    for row in report["toggles"]:
        point_drop = row["base"] - row["alt"]
        win_drop = row["baseWin"] - row["altWin"]
        if row["id"] == "NYJ@KC" and (point_drop < 3.5 or win_drop < 0.10):
            errors.append(f"KC drop {point_drop:.2f} pts / {win_drop:.2f} win")
        if row["id"] == "TB@CHI" and (point_drop < 3.0 or win_drop < 0.08):
            errors.append(f"CHI drop {point_drop:.2f} pts / {win_drop:.2f} win")
        if point_drop <= 0 or win_drop <= 0:
            errors.append(f"{row['id']} backup raised points {row['base']:.1f}->{row['alt']:.1f} win {row['baseWin']:.2f}->{row['altWin']:.2f}")
    return errors[:30]
